import { reviewWheels, stage } from "./review-wheels-browser.mjs";

const prefix = "p_0_1_1_1__0_1_1_1_4__0_1_1_83_";
await reviewWheels({
  study: "ratchet-contact",
  phases: {
    [prefix + "4"]: 6.25,
    [prefix + "14"]: 0,
    [prefix + "15"]: stage === "after" ? -1.8 : 0,
    [prefix + "1__0_1_1_84_3"]: stage === "after" ? 1.8 : 0,
  },
  closeups: [{ key: "ratchet", center: [0, 8.1, -0.835], cameraZ: 7.5, settleMs: 500 }],
});
