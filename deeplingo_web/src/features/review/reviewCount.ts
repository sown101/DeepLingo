// The review queue preview counts at most `max_items` selected items, so a preview of one item
// can never say more than "1". Screens that show a count ask for this cap and show "20+" at it.
// The backend study plan uses the same cap for its review proposal.
export const REVIEW_COUNT_CAP = 20;

export function reviewCountText(count: number, noun: string): string {
  const shown = count >= REVIEW_COUNT_CAP ? `${REVIEW_COUNT_CAP}+` : String(count);
  return `${shown} ${count === 1 ? noun : `${noun}s`}`;
}
