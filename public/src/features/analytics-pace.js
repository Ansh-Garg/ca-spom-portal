/** Pure analytics & pacing calculators (zero heavy chart library bloat). */
export function buildSparklinePoints(values = [], width = 280, height = 44, pad = 4) {
  if (!values.length) return '';
  const max = Math.max(1, ...values.map((v) => Number(v) || 0));
  if (values.length === 1) {
    const y = height - pad - ((Number(values[0]) || 0) / max) * (height - pad * 2);
    return `0,${y.toFixed(1)} ${width},${y.toFixed(1)}`;
  }
  return values.map((v, i) => {
    const x = (i / (values.length - 1)) * width;
    const y = height - pad - ((Number(v) || 0) / max) * (height - pad * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');
}

export function estimateDailyPace(remainingUnits, daysLeft) {
  const rem = Math.max(0, Number(remainingUnits) || 0);
  const d = Math.max(1, Number(daysLeft) || 1);
  return {
    remaining: rem,
    daysLeft: d,
    perDay: Number((rem / d).toFixed(2)),
  };
}
