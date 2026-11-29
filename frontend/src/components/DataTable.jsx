import { useMemo } from 'react'
import {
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

/**
 * Sortable, paginated table (TanStack Table v9) rendered with shadcn's Table.
 * columns: [{ key, label, render?(row), align?: 'left', sortValue?(row), sortable?: false }]
 */
export default function DataTable({ columns, rows, empty = 'No rows', initialSort, pageSize = 25, onRowClick, isSelected }) {
  const defs = useMemo(() => columns.map((c) => ({
    id: c.key,
    accessorFn: c.sortValue || ((r) => r[c.key]),
    header: c.label,
    cell: (ctx) => (c.render ? c.render(ctx.row.original) : ctx.row.original[c.key]),
    sortFn: (a, b, id) => {
      const x = a.getValue(id), y = b.getValue(id)
      return typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), 'en', { numeric: true })
    },
    sortUndefined: 'last',
    enableSorting: c.sortable !== false,
    meta: { align: c.align },
  })), [columns])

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
      <Table>
        <TableHeader>
          {table.getHeaderGroups().map((hg) => (
            <TableRow key={hg.id} className="hover:bg-transparent">
              {hg.headers.map((h) => {
                const right = h.column.columnDef.meta?.align !== 'left'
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
                  className={cn('tabular-nums', cell.column.columnDef.meta?.align !== 'left' && 'text-right')}>
                  {flexRender(cell.column.columnDef.cell, cell.getContext())}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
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
