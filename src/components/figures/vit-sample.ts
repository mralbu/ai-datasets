// The ImageNet photo the ViT figure cuts into patches, shared with its caption.
import { getSamples, labelOf } from '../../lib/data';

export function vitSample() {
  const s = getSamples('imagenet');
  if (!s) return undefined;
  // A sample whose subject fills the center of the crop; any sample works if it is missing.
  const row = s.rows.find((r) => labelOf(s, 'label', r.row.label).startsWith('black swan')) ?? s.rows[0];
  if (!row) return undefined;
  return { row, label: labelOf(s, 'label', row.row.label).split(',')[0].trim() };
}
