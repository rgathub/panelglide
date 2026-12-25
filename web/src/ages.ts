/** Age ratings: the youngest a comic is for, and its name. */
import { t } from "./i18n";
export const AGES: [number, string][] = [[0, t("Everyone")], [10, "10+"], [13, t("Teen 13+")], [17, t("Mature 17+")], [18, t("Adults 18+")]];
export const ageName = (age: number | null) => AGES.find(([a]) => a === age)?.[1] ?? t("no rating");
