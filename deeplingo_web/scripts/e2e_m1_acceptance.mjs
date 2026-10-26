// Full M1 acceptance always drives all four tools. Live remains separately gated.
import { runHarness } from "./m1_runtime_helpers.mjs";
process.exitCode = await runHarness({ tool: "all" });
