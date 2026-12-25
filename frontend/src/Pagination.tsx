import { ChevronLeft, ChevronRight } from "lucide-react";

type Props = {
  total: number;
  page: number;
  pageSize: number;
  pageSizes?: number[];
  onPageChange: (page: number) => void;
  onPageSizeChange?: (size: number) => void;
};

export function paginate<T>(items: T[], page: number, pageSize: number): { slice: T[]; safePage: number; totalPages: number } {
  const totalPages = Math.max(1, Math.ceil(items.length / pageSize));
  const safePage = Math.min(Math.max(1, page), totalPages);
  const start = (safePage - 1) * pageSize;
  return { slice: items.slice(start, start + pageSize), safePage, totalPages };
}

export default function Pagination({
  total,
  page,
  pageSize,
  pageSizes = [5, 10, 20],
  onPageChange,
  onPageSizeChange,
}: Props) {
  if (total === 0) return null;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const safePage = Math.min(Math.max(1, page), totalPages);
  const from = (safePage - 1) * pageSize + 1;
  const to = Math.min(total, safePage * pageSize);

  const pages: (number | "…")[] = [];
  if (totalPages <= 7) {
    for (let i = 1; i <= totalPages; i++) pages.push(i);
  } else {
    pages.push(1);
    if (safePage > 3) pages.push("…");
    for (let i = Math.max(2, safePage - 1); i <= Math.min(totalPages - 1, safePage + 1); i++) {
      pages.push(i);
    }
    if (safePage < totalPages - 2) pages.push("…");
    pages.push(totalPages);
  }

  return (
    <div className="pager" role="navigation" aria-label="Pagination">
      <span className="pager-info">
        Showing <strong>{from}–{to}</strong> of <strong>{total}</strong>
      </span>
      <div className="pager-right">
        {onPageSizeChange && total > Math.min(...pageSizes) && (
          <label className="pager-size">
            <span className="muted small">Per page</span>
            <select
              aria-label="Items per page"
              value={pageSize}
              onChange={(e) => {
                onPageSizeChange(Number(e.target.value));
                onPageChange(1);
              }}
            >
              {pageSizes.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
        )}
        {totalPages > 1 && (
          <div className="pager-btns">
            <button
              type="button"
              className="pager-btn"
              disabled={safePage <= 1}
              aria-label="Previous page"
              onClick={() => onPageChange(safePage - 1)}
            >
              <ChevronLeft size={15} aria-hidden="true" />
            </button>
            {pages.map((p, idx) =>
              p === "…" ? (
                <span key={`e-${idx}`} className="pager-ellipsis">
                  …
                </span>
              ) : (
                <button
                  key={p}
                  type="button"
                  className={`pager-btn${p === safePage ? " active" : ""}`}
                  aria-current={p === safePage ? "page" : undefined}
                  onClick={() => onPageChange(p)}
                >
                  {p}
                </button>
              ),
            )}
            <button
              type="button"
              className="pager-btn"
              disabled={safePage >= totalPages}
              aria-label="Next page"
              onClick={() => onPageChange(safePage + 1)}
            >
              <ChevronRight size={15} aria-hidden="true" />
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
