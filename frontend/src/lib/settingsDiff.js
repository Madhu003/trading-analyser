/** Which settings differ between the form and the ones a result was made with (numbers compared as numbers). */
export function changedSettings(form, used, keys) {
  if (!form || !used) return []
  const same = (a, b) => {
    if (Array.isArray(a) || Array.isArray(b)) return JSON.stringify(a || []) === JSON.stringify(b || [])
    const na = a === '' || a == null ? '' : a
    const nb = b === '' || b == null ? '' : b
    if (na !== '' && nb !== '' && !Number.isNaN(Number(na)) && !Number.isNaN(Number(nb)) && typeof na !== 'boolean') return Number(na) === Number(nb)
    return String(na) === String(nb)
  }
  return (keys || Object.keys(form)).filter((k) => k in used && !same(form[k], used[k]))
}
