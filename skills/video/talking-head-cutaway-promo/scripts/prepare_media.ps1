[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$InputVideo,
    [string]$WorkDir = 'work',
    [int]$Width = 1080,
    [int]$Height = 1920,
    [int]$TargetFps = 30,
    # How to fit footage that is not already ${Width}:${Height}. Never distorts.
    # crop = fill the frame and cut the overflow; pad = show everything with bars.
    [ValidateSet('crop', 'pad')]
    [string]$Fit = 'crop',
    # Which part to keep when cropping: 0 = left/top, 0.5 = centre, 1 = right/bottom.
    [ValidateRange(0.0, 1.0)][double]$FocusX = 0.5,
    [ValidateRange(0.0, 1.0)][double]$FocusY = 0.5,
    [string]$PadColor = 'black',
    [string]$SilenceNoiseDb = '-32dB',
    [double]$MinSilenceSec = 0.40
)

$ErrorActionPreference = 'Stop'

$ResolvedInput = (Resolve-Path -LiteralPath $InputVideo).Path
if (-not (Test-Path -LiteralPath $WorkDir)) {
    New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null
}
$ResolvedWork = (Resolve-Path -LiteralPath $WorkDir).Path
$OutVideo = Join-Path $ResolvedWork 'raw_cfr.mp4'
$PreAudio = Join-Path $ResolvedWork '_voice_pre.wav'
$OutAudio = Join-Path $ResolvedWork 'voice_clean.wav'
$OutSilences = Join-Path $ResolvedWork 'silences.json'

function Invoke-Native {
    param(
        [Parameter(Mandatory = $true)][string]$Exe,
        [Parameter(Mandatory = $true)][string[]]$Args,
        [switch]$CaptureStderr
    )
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        if ($CaptureStderr) {
            $output = & $Exe @Args 2>&1 | ForEach-Object { $_.ToString() }
            $code = $LASTEXITCODE
            return [PSCustomObject]@{ ExitCode = $code; Output = ($output -join "`n") }
        } else {
            & $Exe @Args
            $code = $LASTEXITCODE
            return [PSCustomObject]@{ ExitCode = $code; Output = '' }
        }
    } finally {
        $ErrorActionPreference = $prev
    }
}

$inv = [System.Globalization.CultureInfo]::InvariantCulture
# Square the pixels first, so anamorphic sources also keep their true shape.
$square = "scale='trunc(iw*sar/2)*2':ih:flags=lanczos,setsar=1"
if ($Fit -eq 'pad') {
    $fitFilter = "scale=${Width}:${Height}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,pad=${Width}:${Height}:(ow-iw)/2:(oh-ih)/2:color=${PadColor}"
} else {
    $fx = $FocusX.ToString($inv)
    $fy = $FocusY.ToString($inv)
    $fitFilter = "scale=${Width}:${Height}:force_original_aspect_ratio=increase:force_divisible_by=2:flags=lanczos,crop=${Width}:${Height}:(iw-ow)*${fx}:(ih-oh)*${fy}"
}

Write-Host "=== Step 1/4: Normalizing video to ${Width}x${Height} ${TargetFps}fps CFR (fit=$Fit, BT.709, no audio) ==="
$vidArgs = @(
    '-y', '-hide_banner', '-loglevel', 'warning',
    '-i', $ResolvedInput,
    '-map', '0:v:0', '-an',
    '-fps_mode', 'cfr', '-r', "$TargetFps",
    '-vf', "$square,$fitFilter,setsar=1,format=yuv420p",
    '-c:v', 'libx264', '-profile:v', 'high', '-level', '4.1',
    '-crf', '15', '-preset', 'fast',
    '-g', "$TargetFps", '-keyint_min', "$TargetFps", '-sc_threshold', '0',
    '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-color_range', 'tv',
    '-x264-params', 'colorprim=bt709:transfer=bt709:colormatrix=bt709:fullrange=off',
    '-movflags', '+faststart',
    $OutVideo
)
$res = Invoke-Native -Exe 'ffmpeg' -Args $vidArgs
if ($res.ExitCode -ne 0) {
    throw "Video normalization failed with exit code $($res.ExitCode)"
}

Write-Host "=== Step 2/4: Extracting & polishing voice track (two-pass loudnorm) ==="
$preChain = 'highpass=f=80,afftdn=nf=-28:tn=1,equalizer=f=280:t=q:w=1.2:g=-1.5,equalizer=f=3200:t=q:w=1.1:g=2.2,acompressor=threshold=-20dB:ratio=2.4:attack=10:release=120:makeup=1'
$preArgs = @(
    '-y', '-hide_banner', '-loglevel', 'warning',
    '-i', $ResolvedInput,
    '-map', '0:a:0', '-vn',
    '-af', $preChain,
    '-ar', '48000', '-ac', '2', '-c:a', 'pcm_f32le',
    $PreAudio
)
$res = Invoke-Native -Exe 'ffmpeg' -Args $preArgs
if ($res.ExitCode -ne 0) {
    throw "Audio pre-processing failed with exit code $($res.ExitCode)"
}

$p1 = Invoke-Native -Exe 'ffmpeg' -Args @(
    '-hide_banner', '-i', $PreAudio,
    '-af', 'loudnorm=I=-14:TP=-1.0:LRA=9:print_format=json',
    '-f', 'null', '-'
) -CaptureStderr
if ($p1.ExitCode -ne 0) {
    throw "Loudnorm pass 1 failed:`n$($p1.Output)"
}
$jsonMatch = [regex]::Match($p1.Output, '\{\s*"input_i"\s*:[\s\S]*?\}')
if (-not $jsonMatch.Success) {
    throw "Failed to parse loudnorm pass 1 JSON:`n$($p1.Output)"
}
$m = $jsonMatch.Value | ConvertFrom-Json

$ln2 = "loudnorm=I=-14:TP=-1.0:LRA=9:measured_I=$($m.input_i):measured_TP=$($m.input_tp):measured_LRA=$($m.input_lra):measured_thresh=$($m.input_thresh):offset=$($m.target_offset):linear=true:print_format=summary"
$p2 = Invoke-Native -Exe 'ffmpeg' -Args @(
    '-y', '-hide_banner', '-i', $PreAudio,
    '-af', $ln2,
    '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le',
    $OutAudio
) -CaptureStderr
if ($p2.ExitCode -ne 0) {
    throw "Loudnorm pass 2 failed:`n$($p2.Output)"
}
Remove-Item -LiteralPath $PreAudio -Force -ErrorAction SilentlyContinue

Write-Host "=== Step 3/4: Detecting silences (noise=${SilenceNoiseDb}, d=${MinSilenceSec}s) ==="
$sdFilter = "silencedetect=noise=${SilenceNoiseDb}:d=${MinSilenceSec}"
$sd = Invoke-Native -Exe 'ffmpeg' -Args @('-hide_banner', '-i', $OutAudio, '-af', $sdFilter, '-f', 'null', '-') -CaptureStderr
if ($sd.ExitCode -ne 0) {
    throw "silencedetect failed:`n$($sd.Output)"
}

$audioProbeRes = Invoke-Native -Exe 'ffprobe' -Args @('-v', 'error', '-show_format', '-show_streams', '-of', 'json', $OutAudio) -CaptureStderr
if ($audioProbeRes.ExitCode -ne 0) {
    throw "ffprobe on voice_clean.wav failed"
}
$audioProbe = $audioProbeRes.Output | ConvertFrom-Json
$audioDuration = [double]$audioProbe.format.duration

$silences = New-Object System.Collections.Generic.List[object]
$pendingStart = $null
foreach ($line in ($sd.Output -split "`r?`n")) {
    if ($line -match 'silence_start:\s*([0-9.eE+-]+)') {
        $pendingStart = [double]::Parse($Matches[1], [System.Globalization.CultureInfo]::InvariantCulture)
    } elseif ($line -match 'silence_end:\s*([0-9.eE+-]+)\s*\|\s*silence_duration:\s*([0-9.eE+-]+)') {
        $endVal = [double]::Parse($Matches[1], [System.Globalization.CultureInfo]::InvariantCulture)
        $durVal = [double]::Parse($Matches[2], [System.Globalization.CultureInfo]::InvariantCulture)
        $startVal = if ($null -ne $pendingStart) { $pendingStart } else { [math]::Max(0.0, $endVal - $durVal) }
        $silences.Add([ordered]@{
            start = [math]::Round($startVal, 4)
            end = [math]::Round($endVal, 4)
            duration = [math]::Round($durVal, 4)
        })
        $pendingStart = $null
    }
}
if ($null -ne $pendingStart) {
    $durVal = [math]::Max(0.0, $audioDuration - $pendingStart)
    $silences.Add([ordered]@{
        start = [math]::Round($pendingStart, 4)
        end = [math]::Round($audioDuration, 4)
        duration = [math]::Round($durVal, 4)
    })
}

$silencePayload = [ordered]@{
    source = 'voice_clean.wav'
    threshold_db = $SilenceNoiseDb
    min_duration_s = $MinSilenceSec
    audio_duration_s = [math]::Round($audioDuration, 4)
    count = $silences.Count
    silences = $silences
}
[System.IO.File]::WriteAllText($OutSilences, ($silencePayload | ConvertTo-Json -Depth 5), (New-Object System.Text.UTF8Encoding($false)))

Write-Host "=== Step 4/4: Verifying outputs ==="
$vpRes = Invoke-Native -Exe 'ffprobe' -Args @('-v', 'error', '-show_format', '-show_streams', '-of', 'json', $OutVideo) -CaptureStderr
if ($vpRes.ExitCode -ne 0) {
    throw "ffprobe on raw_cfr.mp4 failed"
}
$vp = $vpRes.Output | ConvertFrom-Json
$vs = $vp.streams | Where-Object { $_.codec_type -eq 'video' } | Select-Object -First 1
$hasAudio = ($vp.streams | Where-Object { $_.codec_type -eq 'audio' }).Count -gt 0

$verLn = Invoke-Native -Exe 'ffmpeg' -Args @(
    '-hide_banner', '-i', $OutAudio,
    '-af', 'loudnorm=I=-14:TP=-1.0:LRA=9:print_format=json',
    '-f', 'null', '-'
) -CaptureStderr
$verMatch = [regex]::Match($verLn.Output, '\{\s*"input_i"\s*:[\s\S]*?\}')
if (-not $verMatch.Success) {
    throw "Failed to measure final voice_clean.wav loudness"
}
$vm = $verMatch.Value | ConvertFrom-Json
$finalI = [double]::Parse($vm.input_i, [System.Globalization.CultureInfo]::InvariantCulture)
$finalTP = [double]::Parse($vm.input_tp, [System.Globalization.CultureInfo]::InvariantCulture)

$errors = @()
if ($vs.width -ne $Width -or $vs.height -ne $Height) { $errors += "Unexpected dimensions: $($vs.width)x$($vs.height)" }
if ($vs.r_frame_rate -ne "$TargetFps/1" -or $vs.avg_frame_rate -ne "$TargetFps/1") { $errors += "Non-exact CFR fps: r=$($vs.r_frame_rate), avg=$($vs.avg_frame_rate)" }
if ($hasAudio) { $errors += "raw_cfr.mp4 unexpectedly has audio" }
if ([math]::Abs($finalI - (-14.0)) -gt 0.5) { $errors += "voice_clean.wav I=$finalI outside -14.0 +/- 0.5 LUFS" }
if ($finalTP -gt -1.0) { $errors += "voice_clean.wav TP=$finalTP exceeds -1.0 dBTP" }

if ($errors.Count -gt 0) {
    throw ("Verification failed:`n - " + ($errors -join "`n - "))
}

Write-Host "Prepared: $OutVideo (${Width}x${Height} @ ${TargetFps}fps), $OutAudio (I=$finalI LUFS, TP=$finalTP dBTP), $OutSilences ($($silences.Count) silences)"
Write-Host "ALL MEDIA PREP CHECKS PASSED."
