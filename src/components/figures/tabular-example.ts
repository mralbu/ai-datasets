import { getSamples } from '../../lib/data';

export const columns = ['Age', 'BMI', 'Pedigree', 'Count'];
const keys = ['patient_age_years', 'body_mass_index', 'diabetes_pedigree_function', 'pregnancy_count'];
export const rows = (getSamples('openml-cc18')?.rows ?? [])
  .filter(r => r.config === 'diabetes')
  .map(r => keys.map(k => Number(r.row[k])));
