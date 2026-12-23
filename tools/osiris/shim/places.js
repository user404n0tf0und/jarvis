import { indexPlaces } from "@/lib/places";
let idx = null; export const loadPlaces = async () => idx ??= indexPlaces(await (await realFetch("/world/data/places.json")).json());
export const serverPlaces = () => idx ?? indexPlaces({ places: [], areas: [], countries: {}, regions: {} });
