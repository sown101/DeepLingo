import { describe, expect, it } from "vitest";
import { REVIEW_COUNT_CAP, reviewCountText } from "./reviewCount";

describe("review count text", () => {
  it("shows the real count below the cap and a plus at it", () => {
    expect(reviewCountText(1, "item")).toBe("1 item");
    expect(reviewCountText(3, "item")).toBe("3 items");
    expect(reviewCountText(REVIEW_COUNT_CAP, "item")).toBe("20+ items");
  });
});
