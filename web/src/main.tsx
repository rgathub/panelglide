/** The language comes first: the rest of the app takes its texts while it loads. */
import { again } from "./speaking";

void again().then(() => import("./app"));
