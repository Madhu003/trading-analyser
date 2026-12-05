/** Which settings differ between the form and the ones a result was made with (numbers compared as numbers). */
export function changedSettings<T extends object>(
  form: T | null | undefined, used: Partial<Record<keyof T, unknown>> | null | undefined, keys?: readonly (keyof T & string)[],
): (keyof T & string)[] {
  if (!form || !used) return []
  const same = (a: unknown, b: unknown): boolean => {
    if (Array.isArray(a) || Array.isArray(b)) return JSON.stringify(a || []) === JSON.stringify(b || [])
    const na = a === '' || a == null ? '' : a
    const nb = b === '' || b == null ? '' : b
    if (na !== '' && nb !== '' && !Number.isNaN(Number(na)) && !Number.isNaN(Number(nb)) && typeof na !== 'boolean') return Number(na) === Number(nb)
    return String(na) === String(nb)
  }
  const list = keys || (Object.keys(form) as (keyof T & string)[])
  return list.filter((k) => k in used && !same(form[k], used[k]))
}
