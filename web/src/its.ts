import { useEffect, useRef } from "preact/hooks";
import { useMe } from "./me";
import { replace } from "./route";

/** A collection opens in its own library. True once that is shown. Choosing another library from there goes to the collections of that one. */
export function useItsLibrary(its: string | null | undefined) {
  const { me, library, pick } = useMe(), was = useRef(false), there = !its || its === library || !me.libraries.some((l) => l.id === its);
  useEffect(() => {
    if (!there && was.current) replace("#/collections");
    else if (!there) pick(its!);
    else if (its) was.current = true;
  }, [its, there]);
  return there;
}
