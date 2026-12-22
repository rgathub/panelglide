/** Age ratings: the youngest a comic is for, and its name. */
export const AGES: [number, string][] = [[0, "Everyone"], [10, "10+"], [13, "Teen 13+"], [17, "Mature 17+"], [18, "Adults 18+"]];
export const ageName = (age: number | null) => AGES.find(([a]) => a === age)?.[1] ?? "no rating";
