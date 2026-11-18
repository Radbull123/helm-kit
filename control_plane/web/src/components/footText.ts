// A card's foot line: the facts it has, in the order given, set apart by a dot; one that is blank is left out.
const FOOT_SEPARATOR = ' · ';

export function footText(facts: readonly string[]): string {
  return facts.filter((fact) => fact !== '').join(FOOT_SEPARATOR);
}
