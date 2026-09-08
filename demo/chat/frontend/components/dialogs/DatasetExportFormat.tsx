import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import type { DatasetExportFormat as Format } from '@/lib/dataset-export';

export function DatasetExportFormat({ format, onChange }: { format: Format; onChange: (value: Format) => void }) {
  return <div className="space-y-1.5">
    <Label>数据集格式</Label>
    <Select value={format} onValueChange={(value) => onChange(value as Format)}>
      <SelectTrigger aria-label="数据集格式"><SelectValue /></SelectTrigger>
      <SelectContent>
        <SelectItem value="parquet">Parquet（保留类型，推荐分析）</SelectItem>
        <SelectItem value="csv">CSV（通用交换）</SelectItem>
        <SelectItem value="json">JSON</SelectItem>
      </SelectContent>
    </Select>
    {format === 'parquet' && <p className="text-xs text-muted-foreground">Parquet 支持覆盖或另存，不支持追加。</p>}
  </div>;
}
