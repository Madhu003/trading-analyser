import { useMemo, type ReactNode } from 'react'
import {
  type ColumnDef, type Row as TableRowModel,
  createPaginatedRowModel, createSortedRowModel, flexRender, rowPaginationFeature, rowSortingFeature,
  sortFn_alphanumeric, sortFn_basic, tableFeatures, useTable,
} from '@tanstack/react-table'
import { LuArrowDown, LuArrowUp, LuArrowUpDown, LuChevronLeft, LuChevronRight } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'

const features = tableFeatures({
  rowSortingFeature,
  sortedRowModel: createSortedRowModel(),
  rowPaginationFeature,
  paginatedRowModel: createPaginatedRowModel(),
  sortFns: { basic: sortFn_basic, alphanumeric: sortFn_alphanumeric },
})

type Features = typeof features

/** One column. `key` is a field of the row (or any id when `render` / `sortValue` compute the value). */
export interface Column<R> {
  key: string
  label: ReactNode
  /** cell content (default: row[key]) */
  render?: (row: R) => ReactNode
  /** value used for sorting (default: row[key]) */
  sortValue?: (row: R) => unknown
  /** numbers are right-aligned by default; 'left' for text */
  align?: 'left'
  sortable?: boolean
}

interface DataTableProps<R> {
  columns: Column<R>[]
  rows: R[] | null | undefined
  empty?: ReactNode
  initialSort?: { key: string; dir?: 'asc' | 'desc' }
  pageSize?: number
  onRowClick?: (row: R) => void
  isSelected?: (row: R) => boolean
}

const field = <R,>(row: R, key: string): unknown => (row as Record<string, unknown>)[key]

/** Sortable, paginated table (TanStack Table v9) rendered with shadcn's Table. */
export default function DataTable<R extends object>({ columns, rows, empty = 'No rows', initialSort, pageSize = 25, onRowClick, isSelected }: DataTableProps<R>) {
  const defs = useMemo(() => columns.map((c) => ({
    id: c.key,
    accessorFn: c.sortValue || ((r: R) => field(r, c.key)),
    header: () => c.label,
    cell: (ctx: { row: TableRowModel<Features, R> }) => (c.render ? c.render(ctx.row.original) : (field(ctx.row.original, c.key) as ReactNode)),
    sortFn: (a: TableRowModel<Features, R>, b: TableRowModel<Features, R>, id: string) => {
      const x = a.getValue(id), y = b.getValue(id)
      return typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), 'en', { numeric: true })
    },
    sortUndefined: 'last' as const,
    enableSorting: c.sortable !== false,
    meta: { align: c.align },
  })) as unknown as ColumnDef<Features, R>[], [columns])

  const table = useTable({
    features,
    columns: defs,
    data: rows || [],
    initialState: {
      sorting: initialSort ? [{ id: initialSort.key, desc: initialSort.dir !== 'asc' }] : [],
      pagination: { pageIndex: 0, pageSize },
    },
  })

  if (!rows?.length) return <p className="py-8 text-center text-sm text-muted-foreground">{empty}</p>
  const pages = table.getPageCount()
  const { pageIndex } = table.state.pagination

  return (
    <div className="space-y-2">
      <div className="max-h-[32rem] overflow-y-auto overscroll-contain rounded-md [scrollbar-gutter:stable]"><Table>
        <TableHeader>
          {table.getHeaderGroups().map((hg) => (
            <TableRow key={hg.id} className="hover:bg-transparent">
              {hg.headers.map((h) => {
                const right = (h.column.columnDef.meta as { align?: string } | undefined)?.align !== 'left'
                const sorted = h.column.getIsSorted()
                const Icon = sorted === 'asc' ? LuArrowUp : sorted === 'desc' ? LuArrowDown : LuArrowUpDown
                return (
                  <TableHead key={h.id} className={cn('whitespace-nowrap', right && 'text-right')}>
                    {h.column.getCanSort() ? (
                      <button type="button" onClick={h.column.getToggleSortingHandler()}
                        className={cn('inline-flex items-center gap-1 hover:text-foreground', right && 'flex-row-reverse')}>
                        {flexRender(h.column.columnDef.header, h.getContext())}
                        <Icon className={cn('size-3 shrink-0', sorted ? 'opacity-100' : 'opacity-30')} aria-hidden />
                      </button>
                    ) : flexRender(h.column.columnDef.header, h.getContext())}
                  </TableHead>
                )
              })}
            </TableRow>
          ))}
        </TableHeader>
        <TableBody>
          {table.getRowModel().rows.map((row) => (
            <TableRow key={row.id} onClick={onRowClick ? () => onRowClick(row.original) : undefined}
              data-state={isSelected?.(row.original) ? 'selected' : undefined}
              className={cn(onRowClick && 'cursor-pointer')}>
              {row.getAllCells().map((cell) => (
                <TableCell key={cell.id}
                  className={cn('tabular-nums', (cell.column.columnDef.meta as { align?: string } | undefined)?.align !== 'left' && 'text-right')}>
                  {flexRender(cell.column.columnDef.cell, cell.getContext())}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table></div>
      {pages > 1 && (
        <div className="flex items-center justify-end gap-2 text-xs text-muted-foreground">
          <span>{rows.length} rows · page {pageIndex + 1} of {pages}</span>
          <Button variant="outline" size="icon-sm" onClick={() => table.previousPage()} disabled={!table.getCanPreviousPage()} aria-label="Previous page">
            <LuChevronLeft />
          </Button>
          <Button variant="outline" size="icon-sm" onClick={() => table.nextPage()} disabled={!table.getCanNextPage()} aria-label="Next page">
            <LuChevronRight />
          </Button>
        </div>
      )}
    </div>
  )
}
