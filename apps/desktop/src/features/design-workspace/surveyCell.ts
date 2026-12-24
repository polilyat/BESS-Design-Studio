// Survey errors identify the starting physical line of a CSV record. Locate the
// original field so comments, quotes, line endings and unrelated values survive.
export function surveyCell(text: string, row: number, column: number) {
  if (row < 2 || column < 0) return undefined;
  const breaks = /\r\n|[\r\n]/g;
  for (let line = 1; line < row; line++) {
    if (!breaks.exec(text)) return undefined;
  }
  let start = breaks.lastIndex;
  const field = /"(?:[^"]|"")*"|[^,\r\n]*/y;
  for (let index = 0; index <= column; index++) {
    field.lastIndex = start;
    const token = field.exec(text)?.[0];
    if (token === undefined) return undefined;
    const end = field.lastIndex;
    if (index === column) {
      const quoted = token.startsWith('"') && token.endsWith('"');
      return { start, end, prefix: '', value: quoted ? token.slice(1, -1).replaceAll('""', '"') : token };
    }
    if (text[end] !== ',') {
      if (index + 1 === column && (!text[end] || /[\r\n]/.test(text[end]))) {
        return { start: end, end, prefix: ',', value: '' };
      }
      return undefined;
    }
    start = end + 1;
  }
}

export function replaceSurveyCell(text: string, cell: NonNullable<ReturnType<typeof surveyCell>>, value: string) {
  const quoted = /[,"\r\n]/.test(value) ? '"' + value.replaceAll('"', '""') + '"' : value;
  return text.slice(0, cell.start) + cell.prefix + quoted + text.slice(cell.end);
}
