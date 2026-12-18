export function normalizeUzPhone(value: string): string | null {
  const digits = value.replace(/\D/g, '');
  if (digits.startsWith('998') && digits.length === 12) {
    return `+${digits}`;
  }
  if (digits.startsWith('0') && digits.length === 10) {
    return `+998${digits.slice(1)}`;
  }
  if (digits.length === 9) {
    return `+998${digits}`;
  }
  return null;
}

export function phoneDigits(value: string): string {
  return value.replace(/\D/g, '');
}
