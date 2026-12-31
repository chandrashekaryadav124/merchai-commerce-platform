import React from 'react';
import { Eye, Star, Store, PackageCheck, PackageX, Award, MessageSquareQuote } from 'lucide-react';
import type {
  ShoppingComparisonData,
  ShoppingProductCard,
  ShoppingReviewAnalysisData,
} from '../../types';
import { NEUTRAL_PRODUCT_PLACEHOLDER } from '../../services/api';
import { resolveProductCardDisplay } from './ShoppingAgentSessionHelper';

interface ProductCardsProps {
  products: ShoppingProductCard[];
  onInspectProduct?: (productId: string) => void;
}

export const ShoppingAgentProductCards: React.FC<ProductCardsProps> = ({
  products,
  onInspectProduct,
}) => {
  if (!products || products.length === 0) return null;

  return (
    <div className="mt-2.5 grid grid-cols-1 sm:grid-cols-2 gap-2.5">
      {products.map((product) => {
        const { imageUrl, basePrice, effectivePrice, hasDiscount, inStock } =
          resolveProductCardDisplay(product, NEUTRAL_PRODUCT_PLACEHOLDER);

        return (
          <div
            key={product.product_id}
            data-testid={`shopping-product-card-${product.product_id}`}
            className="bg-[#FAF9F6] border border-[#DCEAF0] rounded-2xl overflow-hidden flex flex-col justify-between shadow-2xs hover:border-[#567C8D]/60 transition"
          >
            <div>
              <div className="relative h-28 bg-white border-b border-[#DCEAF0]/70 overflow-hidden flex items-center justify-center">
                <img
                  src={imageUrl}
                  alt={product.product_name}
                  onError={(e) => {
                    (e.currentTarget as HTMLImageElement).src = NEUTRAL_PRODUCT_PLACEHOLDER;
                  }}
                  className="w-full h-full object-cover"
                />
                {hasDiscount && basePrice !== null && effectivePrice !== null && (
                  <span className="absolute top-2 left-2 bg-[#FCA311] text-[#14213D] text-[9px] font-extrabold px-2 py-0.5 rounded-full shadow-2xs">
                    SAVE ₹{(basePrice - effectivePrice).toFixed(0)}
                  </span>
                )}
                {typeof product.rating_average === 'number' && (
                  <span className="absolute top-2 right-2 bg-white/95 text-[#14213D] text-[10px] font-bold px-1.5 py-0.5 rounded-md border border-[#DCEAF0] flex items-center space-x-0.5 shadow-2xs">
                    <Star className="w-2.5 h-2.5 text-[#FCA311] fill-[#FCA311]" />
                    <span>{product.rating_average.toFixed(1)}</span>
                    {typeof product.rating_count === 'number' && product.rating_count > 0 && (
                      <span className="text-[#667085] font-normal">({product.rating_count})</span>
                    )}
                  </span>
                )}
              </div>

              <div className="p-2.5 space-y-1">
                <div className="flex items-center justify-between gap-1 text-[10px] text-[#567C8D]">
                  <span className="font-semibold truncate">
                    {product.brand || product.category || 'Catalog Item'}
                  </span>
                  {product.store_name && (
                    <span className="inline-flex items-center space-x-1 text-[#667085] truncate max-w-[55%]">
                      <Store className="w-2.5 h-2.5 shrink-0" />
                      <span className="truncate">{product.store_name}</span>
                    </span>
                  )}
                </div>

                <h4
                  className="text-xs font-bold text-[#14213D] line-clamp-2 leading-snug"
                  title={product.product_name}
                >
                  {product.product_name}
                </h4>
              </div>
            </div>

            <div className="px-2.5 pb-2.5 pt-1.5 border-t border-[#DCEAF0]/60 flex items-center justify-between gap-2">
              <div>
                <div className="flex items-baseline space-x-1.5">
                  <span className="text-xs font-extrabold text-[#14213D]">
                    {effectivePrice !== null ? `₹${effectivePrice.toLocaleString('en-IN')}` : 'Price N/A'}
                  </span>
                  {hasDiscount && basePrice !== null && (
                    <span className="text-[10px] text-[#667085] line-through">
                      ₹{basePrice.toLocaleString('en-IN')}
                    </span>
                  )}
                </div>
                <span
                  className={`inline-flex items-center space-x-1 text-[10px] font-semibold ${
                    inStock ? 'text-[#15803D]' : 'text-[#B42318]'
                  }`}
                >
                  {inStock ? (
                    <>
                      <PackageCheck className="w-2.5 h-2.5" />
                      <span>In Stock ({product.stock_quantity})</span>
                    </>
                  ) : (
                    <>
                      <PackageX className="w-2.5 h-2.5" />
                      <span>Out of Stock</span>
                    </>
                  )}
                </span>
              </div>

              {onInspectProduct && (
                <button
                  type="button"
                  onClick={() => onInspectProduct(product.product_id)}
                  className="px-2.5 py-1.5 bg-[#14213D] hover:bg-[#0B132B] text-white rounded-lg text-[10px] font-bold transition flex items-center space-x-1 cursor-pointer shrink-0"
                >
                  <Eye className="w-3 h-3 text-[#FCA311]" />
                  <span>Details</span>
                </button>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
};

interface ComparisonTableProps {
  comparison: ShoppingComparisonData;
  onInspectProduct?: (productId: string) => void;
}

export const ShoppingAgentComparisonTable: React.FC<ComparisonTableProps> = ({
  comparison,
  onInspectProduct,
}) => {
  if (!comparison?.found || !comparison.comparison_table || comparison.comparison_table.length === 0) {
    return null;
  }

  return (
    <div
      data-testid="shopping-comparison-table"
      className="mt-2.5 rounded-2xl border border-[#DCEAF0] bg-[#FAF9F6] overflow-hidden"
    >
      {comparison.highlights && (
        <div className="px-3 py-2 bg-[#14213D] text-white flex flex-wrap gap-2 items-center text-[10px]">
          <Award className="w-3.5 h-3.5 text-[#FCA311] shrink-0" />
          {comparison.highlights.lowest_price_product && (
            <span className="px-2 py-0.5 rounded-full bg-white/10 border border-white/15">
              Best Price: <strong className="text-[#FCA311]">{comparison.highlights.lowest_price_product}</strong>
            </span>
          )}
          {comparison.highlights.highest_rated_product && (
            <span className="px-2 py-0.5 rounded-full bg-white/10 border border-white/15">
              Top Rated: <strong className="text-[#87CEEB]">{comparison.highlights.highest_rated_product}</strong>
            </span>
          )}
        </div>
      )}

      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse text-[11px]">
          <thead>
            <tr className="bg-white border-b border-[#DCEAF0] text-[#567C8D] uppercase tracking-wider text-[10px]">
              <th className="py-2 px-2.5 font-bold">Product</th>
              <th className="py-2 px-2.5 font-bold">Price</th>
              <th className="py-2 px-2.5 font-bold">Brand</th>
              <th className="py-2 px-2.5 font-bold">Rating</th>
              <th className="py-2 px-2.5 font-bold">Stock</th>
              <th className="py-2 px-2.5 font-bold">Seller</th>
              <th className="py-2 px-2.5 font-bold">Review Insights</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#DCEAF0]/70 bg-white/70">
            {comparison.comparison_table.map((row) => {
              const hasOrig = Boolean(
                row.base_price && row.effective_price && row.effective_price < row.base_price
              );
              return (
                <tr key={row.product_id} className="hover:bg-white transition">
                  <td className="py-2 px-2.5 font-bold text-[#14213D] min-w-[130px]">
                    {onInspectProduct ? (
                      <button
                        type="button"
                        onClick={() => onInspectProduct(row.product_id)}
                        className="text-left hover:text-[#567C8D] underline decoration-[#DCEAF0] cursor-pointer"
                      >
                        {row.product_name}
                      </button>
                    ) : (
                      row.product_name
                    )}
                  </td>
                  <td className="py-2 px-2.5 whitespace-nowrap">
                    <span className="font-extrabold text-[#14213D]">
                      {row.effective_price != null
                        ? `₹${Number(row.effective_price).toLocaleString('en-IN')}`
                        : 'N/A'}
                    </span>
                    {hasOrig && (
                      <span className="block text-[9px] text-[#667085] line-through">
                        ₹{Number(row.base_price).toLocaleString('en-IN')}
                      </span>
                    )}
                  </td>
                  <td className="py-2 px-2.5 text-[#1F2937]">{row.brand || '—'}</td>
                  <td className="py-2 px-2.5 whitespace-nowrap">
                    {row.rating_average != null ? (
                      <span className="inline-flex items-center space-x-1 font-semibold text-[#14213D]">
                        <Star className="w-3 h-3 text-[#FCA311] fill-[#FCA311]" />
                        <span>{Number(row.rating_average).toFixed(1)}</span>
                        {row.rating_count != null && (
                          <span className="text-[10px] text-[#667085]">({row.rating_count})</span>
                        )}
                      </span>
                    ) : (
                      'N/A'
                    )}
                  </td>
                  <td className="py-2 px-2.5 whitespace-nowrap">
                    <span
                      className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                        row.is_available && (row.stock_quantity ?? 0) > 0
                          ? 'bg-emerald-50 text-[#15803D]'
                          : 'bg-red-50 text-[#B42318]'
                      }`}
                    >
                      {row.is_available && (row.stock_quantity ?? 0) > 0
                        ? `${row.stock_quantity} left`
                        : 'Unavailable'}
                    </span>
                  </td>
                  <td className="py-2 px-2.5 text-[#567C8D] min-w-[100px]">{row.store_name || 'Verified'}</td>
                  <td className="py-2 px-2.5 min-w-[140px]">
                    <div className="space-y-1">
                      {row.positive_themes && row.positive_themes.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {row.positive_themes.slice(0, 3).map((t, i) => (
                            <span
                              key={i}
                              className="px-1.5 py-0.5 rounded bg-emerald-50 text-[#15803D] text-[9px] font-medium"
                            >
                              +{t}
                            </span>
                          ))}
                        </div>
                      )}
                      {row.negative_themes && row.negative_themes.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {row.negative_themes.slice(0, 3).map((t, i) => (
                            <span
                              key={i}
                              className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 text-[9px] font-medium"
                            >
                              -{t}
                            </span>
                          ))}
                        </div>
                      )}
                      {(!row.positive_themes?.length && !row.negative_themes?.length) && (
                        <span className="text-[10px] text-[#667085]">
                          {row.total_reviews_analyzed ? `${row.total_reviews_analyzed} reviews` : 'No themes yet'}
                        </span>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
};

export const ShoppingAgentReviewCard: React.FC<{ review: ShoppingReviewAnalysisData }> = ({
  review,
}) => {
  if (!review?.found) return null;

  return (
    <div
      data-testid="shopping-review-summary"
      className="mt-2.5 p-2.5 rounded-2xl bg-[#FAF9F6] border border-[#DCEAF0] text-[11px] space-y-1.5"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center space-x-1.5 font-bold text-[#14213D]">
          <MessageSquareQuote className="w-3.5 h-3.5 text-[#567C8D]" />
          <span className="truncate">{review.product_name || 'Customer Review Insights'}</span>
        </div>
        {review.average_rating != null && (
          <span className="inline-flex items-center space-x-1 px-2 py-0.5 rounded-md bg-white border border-[#DCEAF0] font-bold text-[#14213D] shrink-0">
            <Star className="w-3 h-3 text-[#FCA311] fill-[#FCA311]" />
            <span>{Number(review.average_rating).toFixed(1)}</span>
            {typeof review.total_reviews === 'number' && (
              <span className="text-[#667085] font-normal">({review.total_reviews})</span>
            )}
          </span>
        )}
      </div>

      <div className="flex flex-wrap gap-1.5">
        {(review.positive_themes || []).map((t, idx) => (
          <span
            key={`pos-${idx}`}
            className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-[#15803D] text-[10px] font-medium"
          >
            + {t}
          </span>
        ))}
        {(review.negative_themes || []).map((t, idx) => (
          <span
            key={`neg-${idx}`}
            className="px-2 py-0.5 rounded-full bg-amber-50 border border-amber-200 text-amber-800 text-[10px] font-medium"
          >
            - {t}
          </span>
        ))}
      </div>
    </div>
  );
};
