export const STUDIO_ANGLES = [
  { slug: "01-front-left", label: "Front left", from: [0.8, 0.45, 1] },
  { slug: "02-front", label: "Front", from: [0, 0.12, 1] },
  { slug: "03-front-right", label: "Front right", from: [-0.8, 0.45, 1] },
  { slug: "04-left", label: "Left", from: [1, 0.12, 0] },
  { slug: "05-right", label: "Right", from: [-1, 0.12, 0] },
  { slug: "06-back-left", label: "Back left", from: [0.8, 0.45, -1] },
  { slug: "07-back", label: "Back", from: [0, 0.12, -1] },
  { slug: "08-top", label: "Top", from: [0, 1, 0.001] },
] as const;
