// Fluent UI themes in CountWell One's blue (light and dark, following Windows).
import { createDarkTheme, createLightTheme, type BrandVariants, type Theme } from "@fluentui/react-components";

const countwell: BrandVariants = {
  10: "#020617",
  20: "#0b1530",
  30: "#0f1f4a",
  40: "#132a63",
  50: "#17357d",
  60: "#1b4198",
  70: "#1e4db3",
  80: "#2563eb",
  90: "#3b74ee",
  100: "#5084f0",
  110: "#6494f2",
  120: "#79a4f4",
  130: "#8eb4f6",
  140: "#a4c4f8",
  150: "#bad4fa",
  160: "#d1e3fc",
};

export const lightTheme: Theme = createLightTheme(countwell);

export const darkTheme: Theme = {
  ...createDarkTheme(countwell),
  colorBrandForeground1: countwell[110],
  colorBrandForeground2: countwell[120],
};
