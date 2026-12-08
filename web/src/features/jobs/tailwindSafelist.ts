/**
 * Tailwind v4 skips files matched by .gitignore when scanning for classes, and the repo's
 * root `lib/` rule covers web/src/lib, so the fit-band classes built in lib/fit.ts are
 * never generated (Good/Partial/Weak badges render without colour). Listing them here
 * makes Tailwind emit them. Delete this file once the ignore rule is narrowed or
 * index.css gets `@source "./lib";`.
 */
export const FIT_CLASS_SAFELIST = [
  'text-fit-strong bg-fit-strong-soft bg-fit-strong',
  'text-fit-good bg-fit-good-soft bg-fit-good',
  'text-fit-partial bg-fit-partial-soft bg-fit-partial',
  'text-fit-weak bg-fit-weak-soft bg-fit-weak',
] as const
