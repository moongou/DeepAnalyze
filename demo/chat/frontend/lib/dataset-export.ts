export type DatasetExportFormat = 'parquet' | 'csv' | 'json';
export function datasetExportOptions(name: string, format: DatasetExportFormat, mode: 'overwrite' | 'append') {
  if (format === 'parquet' && mode === 'append') throw new Error('Parquet 暂不支持追加，请选择覆盖或新的数据集名称。');
  const datasetName = name.replace(/\.(?:csv|json|parquet)$/i, '');
  return { datasetName, filename: `${datasetName}.${format}`, format, mode };
}
