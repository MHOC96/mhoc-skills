import type React from "react";
import type { EditPlan, PlanGraphic } from "../types";

/** Every graphic draws inside a size x size box centred on 0,0; the layer positions it. */
export interface GraphicProps {
  g: PlanGraphic;
  frame: number;
  theme: EditPlan["theme"];
}
export type GraphicComponent = React.FC<GraphicProps>;
