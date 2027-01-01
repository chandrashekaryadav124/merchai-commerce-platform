import type {
  Product,
  SupportTicket,
  AIListingResponse,
  AISellerAdvisorResponse,
  DemandForecastItem,
  RAGQueryResponse,
  AdminMetrics,
  FraudAlert,
  ChatMessage,
  ChatConversationResponse,
  ChatConversationSummary,
  Phase2HealthStatus,
  ShoppingAgentChatRequest,
  ShoppingAgentChatResponse,
  SalesTrendPoint,
  OrderStatusDistributionItem,
  CategoryPerformanceItem,
  TopSellerItem,
  ActivityLogItem,
  SellerAnalytics,
  SellerTopProduct,
  SellerOrderStatusCount,
  SellerCustomerReview,
  OperationsMetrics,
  OperationsStatusDistributionItem,
  OperationsWarehouseDistributionItem,
  Shipment,
  InventorySnapshot,
  SupportMetrics,
  SupportCreationTrendPoint,
  CustomerFinancialOverview,
  CustomerSpendingTrendPoint,
  SellerFinancialAnalytics,
  SellerSalesTrendPoint,
  SellerCategoryPerformanceItem,
  SellerPaymentMethodDistributionItem,
  SellerTransactionItem,
  AdminFinancialOverview,
  PaymentStatusDistributionItem,
  PlatformGrowthPoint,
  RecentTransactionItem,
  SellerProductDetail,
  SellerProductCreatePayload,
  SellerProductUpdatePayload,
  ImageUploadResult,
  InventoryAdjustmentPayload,
  InventoryAdjustmentResult,
  SellerInventorySummary,
  InventoryHistoryItem,
  SellerOrderDetail,
  CourierPartner,
  ShipmentDetail,
  ReadyForPickupItem,
  ShipmentCreatePayload,
  ShipmentStatusUpdatePayload,
  CustomerOrderTracking
} from '../types';

const RAW_API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1').trim().replace(/\/+$/, '');
const API_BASE = RAW_API_BASE.endsWith('/api/v1') ? RAW_API_BASE : `${RAW_API_BASE}/api/v1`;

function getAuthHeaders(): Record<string, string> {
  const token = localStorage.getItem('access_token');
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  return headers;
}

function getMultipartAuthHeaders(): Record<string, string> {
  const token = localStorage.getItem('access_token');
  const headers: Record<string, string> = {};
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  return headers;
}

// === AUTHENTICATION API ===
export async function loginUser(email: string, password: string) {
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({ detail: 'Login failed' }));
    throw new Error(errorData.detail || 'Failed to authenticate');
  }
  return res.json();
}

export async function setInitialPassword(email: string, new_password: string) {
  const res = await fetch(`${API_BASE}/auth/set-password`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, new_password }),
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({ detail: 'Password setup failed' }));
    throw new Error(errorData.detail || 'Failed to set password');
  }
  return res.json();
}

export async function registerUser(payload: {
  full_name: string;
  email: string;
  password: string;
  role: string;
  gender?: string;
  age?: number;
  state?: string;
  city?: string;
  pincode_prefix?: number;
  preferred_device?: string;
  preferred_payment_method?: string;
}) {
  const res = await fetch(`${API_BASE}/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({ detail: 'Registration failed' }));
    throw new Error(errorData.detail || 'Failed to register account');
  }
  return res.json();
}

export async function fetchCurrentUser() {
  const res = await fetch(`${API_BASE}/auth/me`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch user profile');
  return res.json();
}

// === HEALTH CHECKS ===
export async function fetchHealthStatus() {
  const res = await fetch(`${API_BASE}/health`);
  if (!res.ok) throw new Error('API server unreachable');
  return res.json();
}

export async function fetchDbHealthStatus() {
  const res = await fetch(`${API_BASE}/health/db`);
  if (!res.ok) throw new Error('Database unreachable');
  return res.json();
}

// === CUSTOMER MY ACCOUNT API ===
export async function fetchCustomerAccountProfile(): Promise<any> {
  const res = await fetch(`${API_BASE}/customer/account/profile`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch customer profile');
  return res.json();
}

export async function fetchCustomerAccountSummary(): Promise<any> {
  const res = await fetch(`${API_BASE}/customer/account/summary`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch customer account summary');
  return res.json();
}

export async function fetchCustomerAccountOrders(page: number = 1, limit: number = 10, statusFilter?: string): Promise<any> {
  const query = new URLSearchParams();
  query.append('page', page.toString());
  query.append('limit', limit.toString());
  if (statusFilter) query.append('status_filter', statusFilter);

  const res = await fetch(`${API_BASE}/customer/account/orders?${query.toString()}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch order history');
  return res.json();
}

export async function fetchCustomerAccountOrderDetail(orderId: string): Promise<any> {
  const res = await fetch(`${API_BASE}/customer/account/orders/${orderId}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch order breakdown');
  return res.json();
}

export async function fetchCustomerAccountShipments(): Promise<any[]> {
  const res = await fetch(`${API_BASE}/customer/account/shipments`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch shipment tracking history');
  return res.json();
}

export async function fetchCustomerFinancialOverview(): Promise<CustomerFinancialOverview> {
  const res = await fetch(`${API_BASE}/customer/account/financial-overview`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch customer financial overview');
  return res.json();
}

export async function fetchCustomerSpendingTrend(): Promise<CustomerSpendingTrendPoint[]> {
  const res = await fetch(`${API_BASE}/customer/account/spending-trend`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch customer spending trend');
  return res.json();
}

export async function fetchCustomerAccountPayments(params?: {
  statusFilter?: string;
  methodFilter?: string;
  limit?: number;
  offset?: number;
}): Promise<any[]> {
  const query = new URLSearchParams();
  if (params?.statusFilter) query.append('status_filter', params.statusFilter);
  if (params?.methodFilter) query.append('method_filter', params.methodFilter);
  if (params?.limit) query.append('limit', params.limit.toString());
  if (params?.offset) query.append('offset', params.offset.toString());

  const qs = query.toString();
  const url = `${API_BASE}/customer/account/payments${qs ? `?${qs}` : ''}`;
  const res = await fetch(url, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch payments history');
  return res.json();
}

export async function fetchCustomerAccountReturns(): Promise<any[]> {
  const res = await fetch(`${API_BASE}/customer/account/returns`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch returns history');
  return res.json();
}

export async function fetchCustomerAccountReviews(): Promise<any[]> {
  const res = await fetch(`${API_BASE}/customer/account/reviews`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch reviews history');
  return res.json();
}

export async function createCustomerAccountReview(payload: {
  order_id?: string;
  product_id: string;
  rating: number;
  review_title: string;
  review_text: string;
}): Promise<any> {
  const res = await fetch(`${API_BASE}/customer/account/reviews`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Failed to submit review');
  return res.json();
}

export async function fetchCustomerAccountTickets(): Promise<any[]> {
  const res = await fetch(`${API_BASE}/customer/account/tickets`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch customer support tickets');
  return res.json();
}

export async function createCustomerAccountTicket(payload: {
  order_id?: string;
  issue_type: string;
  customer_message: string;
}): Promise<any> {
  const res = await fetch(`${API_BASE}/customer/account/tickets`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Failed to submit support ticket');
  return res.json();
}

// === PRODUCTS API ===
export const NEUTRAL_PRODUCT_PLACEHOLDER =
  'data:image/svg+xml;utf8,<svg xmlns="http://www.w3.org/2000/svg" width="600" height="400" viewBox="0 0 600 400" fill="none"><rect width="600" height="400" fill="%23FAF9F6"/><rect x="20" y="20" width="560" height="360" rx="16" fill="%23FFFFFF" stroke="%23DCEAF0" stroke-width="2" stroke-dasharray="6 6"/><circle cx="300" cy="180" r="32" fill="%23DCEAF0"/><path d="M288 180l8 8 16-16" stroke="%23567C8D" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/><text x="300" y="245" font-family="system-ui, sans-serif" font-size="13" font-weight="700" fill="%23567C8D" text-anchor="middle">MERCHAI VERIFIED PRODUCT</text><text x="300" y="268" font-family="system-ui, sans-serif" font-size="11" font-weight="500" fill="%23667085" text-anchor="middle">Image Dispatch Pending from Merchant</text></svg>';

export interface FetchProductsParams {
  category?: string;
  search?: string;
  min_price?: number;
  max_price?: number;
  limit?: number;
  offset?: number;
  sort?: 'featured' | 'price_asc' | 'price_desc' | 'rating';
}

export interface PaginatedProductsResponse {
  total: number;
  items: Product[];
}

export async function fetchProducts(params?: FetchProductsParams): Promise<PaginatedProductsResponse> {
  const query = new URLSearchParams();
  if (params?.category) query.append('category', params.category);
  if (params?.search) query.append('search', params.search);
  if (params?.min_price !== undefined) query.append('min_price', params.min_price.toString());
  if (params?.max_price !== undefined) query.append('max_price', params.max_price.toString());
  if (params?.limit !== undefined) query.append('limit', params.limit.toString());
  if (params?.offset !== undefined) query.append('offset', params.offset.toString());
  if (params?.sort) query.append('sort', params.sort);

  const res = await fetch(`${API_BASE}/products?${query.toString()}`);
  if (!res.ok) throw new Error('Failed to fetch products');
  const data = await res.json();
  const items = (data.items || []).map((p: any) => {
    const hasImages = Array.isArray(p.images) && p.images.length > 0;
    const resolvedImages = hasImages ? p.images : (p.image_url ? [p.image_url] : [NEUTRAL_PRODUCT_PLACEHOLDER]);
    const basePrice = p.price ?? p.selling_price ?? 0;
    const sellingPrice = p.selling_price ?? basePrice;
    const discountPrice = (p.discount_price != null && p.discount_price < basePrice) ? p.discount_price : undefined;

    return {
      ...p,
      id: p.product_id,
      name: p.product_name,
      base_price: basePrice,
      selling_price: sellingPrice,
      discount_price: discountPrice,
      rating_avg: p.rating_average ?? undefined,
      rating_count: p.rating_count ?? undefined,
      store_name: p.store_name || (p.brand && p.brand.toLowerCase() !== 'generic' ? p.brand : 'Verified Seller'),
      category: p.category,
      subcategory: p.subcategory || 'General',
      description: p.description || '',
      images: resolvedImages,
      image_url: resolvedImages[0]
    };
  });
  return {
    total: typeof data.total === 'number' ? data.total : items.length,
    items
  };
}

export async function fetchProductDetails(productId: string): Promise<Product> {
  const res = await fetch(`${API_BASE}/products/${productId}`);
  if (!res.ok) throw new Error('Failed to fetch product details');
  const p = await res.json();
  const hasImages = Array.isArray(p.images) && p.images.length > 0;
  const resolvedImages = hasImages ? p.images : (p.image_url ? [p.image_url] : [NEUTRAL_PRODUCT_PLACEHOLDER]);
  const basePrice = p.price ?? p.selling_price ?? 0;
  const sellingPrice = p.selling_price ?? basePrice;
  const discountPrice = (p.discount_price != null && p.discount_price < basePrice) ? p.discount_price : undefined;

  return {
    ...p,
    id: p.product_id,
    name: p.product_name,
    base_price: basePrice,
    selling_price: sellingPrice,
    discount_price: discountPrice,
    rating_avg: p.rating_average ?? undefined,
    rating_count: p.rating_count ?? undefined,
    store_name: p.store_name || (p.brand && p.brand.toLowerCase() !== 'generic' ? p.brand : 'Verified Seller'),
    category: p.category,
    subcategory: p.subcategory || 'General',
    description: p.description || '',
    images: resolvedImages,
    image_url: resolvedImages[0]
  };
}

export async function createProduct(payload: {
  store_id?: string;
  product_name: string;
  category: string;
  subcategory?: string;
  brand?: string;
  price: number;
  cost_price?: number;
  stock_quantity: number;
  description?: string;
  image_url?: string;
}): Promise<Product> {
  const res = await fetch(`${API_BASE}/products`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({ detail: 'Creation failed' }));
    throw new Error(errorData.detail || 'Failed to create product');
  }
  return res.json();
}

function getCategoryIconName(category: string): string {
  const cat = category.toLowerCase();
  if (cat.includes('footwear') || cat.includes('shoe')) return 'Footwear';
  if (cat.includes('fashion') || cat.includes('cloth')) return 'Shirt';
  if (cat.includes('grocery') || cat.includes('fruit')) return 'ShoppingBag';
  if (cat.includes('kitchen') || cat.includes('home')) return 'Home';
  if (cat.includes('beauty') || cat.includes('personal')) return 'Sparkles';
  if (cat.includes('elect') || cat.includes('mobile')) return 'Smartphone';
  return 'Tag';
}

export async function fetchCategories(): Promise<{ id: number; name: string; slug: string; icon: string }[]> {
  try {
    const res = await fetch(`${API_BASE}/products/categories`);
    if (res.ok) {
      const catList: string[] = await res.json();
      if (Array.isArray(catList) && catList.length > 0) {
        return catList.map((c, idx) => ({
          id: idx + 1,
          name: c,
          slug: c.toLowerCase().replace(/[^a-z0-9]+/g, '-'),
          icon: getCategoryIconName(c)
        }));
      }
    }
  } catch {
    // fallback below
  }
  return [
    { id: 1, name: 'Footwear', slug: 'footwear', icon: 'Footwear' },
    { id: 2, name: 'Fashion', slug: 'fashion', icon: 'Shirt' },
    { id: 3, name: 'Grocery', slug: 'grocery', icon: 'ShoppingBag' },
    { id: 4, name: 'Home & Kitchen', slug: 'home-kitchen', icon: 'Home' },
    { id: 5, name: 'Beauty', slug: 'beauty', icon: 'Sparkles' },
    { id: 6, name: 'Electronics', slug: 'electronics', icon: 'Smartphone' },
    { id: 7, name: 'Sports', slug: 'sports', icon: 'Tag' },
    { id: 8, name: 'Bags', slug: 'bags', icon: 'Tag' }
  ];
}

export async function fetchStores(): Promise<any[]> {
  const res = await fetch(`${API_BASE}/sellers`);
  if (!res.ok) return [];
  return res.json();
}

async function parseResponseError(res: Response, defaultMsg: string): Promise<Error> {
  let detailMsg = defaultMsg;
  try {
    const data = await res.json();
    if (typeof data.detail === 'string') {
      detailMsg = data.detail;
    } else if (Array.isArray(data.detail) && data.detail[0]?.msg) {
      detailMsg = data.detail[0].msg;
    } else if (data.message) {
      detailMsg = data.message;
    }
  } catch {
    if (res.status === 405) {
      detailMsg = 'Method Not Allowed (HTTP 405): The API route does not support this HTTP method.';
    } else if (res.status === 401) {
      detailMsg = 'Session expired or unauthenticated (HTTP 401). Please sign in again.';
    } else if (res.status === 403) {
      detailMsg = 'Access Forbidden (HTTP 403): You do not have permission to perform this seller operation.';
    } else if (res.status === 404) {
      detailMsg = 'Endpoint Not Found (HTTP 404): The requested seller route was not found.';
    } else if (res.status === 400) {
      detailMsg = 'Invalid Request Data (HTTP 400): Please verify your input parameters.';
    }
  }
  return new Error(detailMsg);
}

export async function fetchMySellerProfile(): Promise<any> {
  const res = await fetch(`${API_BASE}/sellers/me`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to fetch seller profile');
  }
  return res.json();
}

export const STORE_TYPES = [
  'Fashion & Footwear',
  'Electronics & Mobiles',
  'Grocery & Daily Essentials',
  'Home & Kitchen',
  'Beauty & Personal Care',
  'Health & Wellness',
  'Books & Stationery',
  'Sports, Toys & Baby Products',
  'Automotive & Accessories',
  'Other / General Store',
] as const;

export const STORE_TYPE_CATEGORY_MAP: Record<string, string[]> = {
  'Fashion & Footwear': ['Footwear', 'Shoes', 'Sandals', 'Clothing', 'Fashion Accessories', 'Fashion', 'Bags'],
  'Electronics & Mobiles': ['Electronics', 'Mobiles', 'Computers', 'Audio', 'Electronic Accessories', 'Mobile Accessories', 'Appliances'],
  'Grocery & Daily Essentials': ['Fruits & Vegetables', 'Groceries', 'Beverages', 'Household Essentials', 'Grocery', 'Pet Supplies'],
  'Home & Kitchen': ['Furniture', 'Kitchenware', 'Home Decor', 'Appliances', 'Home & Kitchen'],
  'Beauty & Personal Care': ['Skincare', 'Haircare', 'Makeup', 'Personal Care', 'Beauty'],
  'Health & Wellness': ['Wellness Products', 'Fitness Accessories', 'Personal Care', 'Health & Wellness', 'Sports'],
  'Books & Stationery': ['Books', 'Notebooks', 'Pens', 'Office Supplies', 'Stationery'],
  'Sports, Toys & Baby Products': ['Sports Equipment', 'Toys', 'Baby Products', 'Sports', 'Baby Care'],
  'Automotive & Accessories': ['Automotive Parts', 'Car Accessories', 'Bike Accessories', 'Automotive Accessories'],
  'Other / General Store': [
    'Grocery', 'Fashion', 'Footwear', 'Home & Kitchen', 'Beauty', 'Sports',
    'Appliances', 'Bags', 'Furniture', 'Books', 'Mobile Accessories',
    'Office Supplies', 'Electronics', 'Health & Wellness', 'Stationery',
    'Toys', 'Personal Care', 'Watches', 'Pet Supplies', 'Baby Care',
    'Automotive Accessories', 'Musical Instruments'
  ]
};

export async function applyForSeller(payload: {
  store_name: string;
  store_type: string;
  business_description?: string;
  contact_email?: string;
  contact_phone?: string;
  business_address?: string;
}): Promise<any> {
  const res = await fetch(`${API_BASE}/sellers/apply`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to submit seller application');
  }
  return res.json();
}

export async function fetchMyPermittedCategories(): Promise<string[]> {
  const res = await fetch(`${API_BASE}/sellers/me/permitted-categories`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) return [];
  return res.json();
}

export async function fetchMySellerProducts(): Promise<any[]> {
  const res = await fetch(`${API_BASE}/sellers/me/products`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to fetch seller inventory');
  }
  return res.json();
}

// === SPRINT 0.3: SELLER PRODUCT CRUD, IMAGES & INVENTORY API ===

export async function uploadSellerProductImages(files: File[]): Promise<ImageUploadResult[]> {
  const formData = new FormData();
  files.forEach((file) => {
    formData.append('files', file);
  });

  const res = await fetch(`${API_BASE}/sellers/me/products/upload-images`, {
    method: 'POST',
    headers: getMultipartAuthHeaders(),
    body: formData,
  });

  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to upload product images');
  }
  return res.json();
}

export async function createSellerProduct(payload: SellerProductCreatePayload): Promise<SellerProductDetail> {
  const res = await fetch(`${API_BASE}/sellers/me/products`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to create product listing');
  }
  return res.json();
}

export async function fetchSellerProductDetail(productId: string): Promise<SellerProductDetail> {
  const res = await fetch(`${API_BASE}/sellers/me/products/${productId}`, {
    headers: getAuthHeaders(),
  });

  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to fetch product details');
  }
  return res.json();
}

export async function updateSellerProduct(
  productId: string,
  payload: SellerProductUpdatePayload
): Promise<SellerProductDetail> {
  const res = await fetch(`${API_BASE}/sellers/me/products/${productId}`, {
    method: 'PUT',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to update product');
  }
  return res.json();
}

export async function updateSellerProductStatus(
  productId: string,
  listingStatus: string
): Promise<{ product_id: string; listing_status: string; success: boolean }> {
  const res = await fetch(`${API_BASE}/sellers/me/products/${productId}/status`, {
    method: 'PATCH',
    headers: getAuthHeaders(),
    body: JSON.stringify({ listing_status: listingStatus }),
  });

  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to update listing status');
  }
  return res.json();
}

export async function archiveSellerProduct(
  productId: string
): Promise<{ product_id: string; action: string; listing_status: string; message: string }> {
  const res = await fetch(`${API_BASE}/sellers/me/products/${productId}`, {
    method: 'DELETE',
    headers: getAuthHeaders(),
  });

  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to archive product');
  }
  return res.json();
}

export async function fetchSellerInventory(statusFilter?: string): Promise<SellerInventorySummary> {
  const url = statusFilter
    ? `${API_BASE}/sellers/me/inventory?status_filter=${encodeURIComponent(statusFilter)}`
    : `${API_BASE}/sellers/me/inventory`;

  const res = await fetch(url, {
    headers: getAuthHeaders(),
  });

  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to fetch seller inventory health');
  }
  return res.json();
}

export async function adjustSellerInventory(
  productId: string,
  payload: InventoryAdjustmentPayload
): Promise<InventoryAdjustmentResult> {
  const res = await fetch(`${API_BASE}/sellers/me/inventory/${productId}/adjust`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to adjust inventory');
  }
  return res.json();
}

export async function fetchSellerInventoryHistory(
  productId?: string,
  limit: number = 50
): Promise<InventoryHistoryItem[]> {
  const url = productId
    ? `${API_BASE}/sellers/me/inventory/history?limit=${limit}&product_id=${encodeURIComponent(productId)}`
    : `${API_BASE}/sellers/me/inventory/history?limit=${limit}`;

  const res = await fetch(url, {
    headers: getAuthHeaders(),
  });

  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to fetch inventory movement audit history');
  }
  return res.json();
}

export async function fetchSellerProductPerformance(productId: string): Promise<any> {
  const res = await fetch(`${API_BASE}/sellers/me/products/${productId}/performance`, {
    headers: getAuthHeaders(),
  });

  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to fetch product performance metrics');
  }
  return res.json();
}

export async function fetchMySellerAnalytics(): Promise<SellerAnalytics> {
  const res = await fetch(`${API_BASE}/sellers/me/analytics`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to fetch seller analytics');
  }
  return res.json();
}

export async function fetchMySellerStores(): Promise<any[]> {
  const res = await fetch(`${API_BASE}/sellers/me/stores`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) return [];
  return res.json();
}

// === ORDERS API ===
export async function placeOrder(payload: {
  customer_id?: string;
  shipping_address: string;
  items: { product_id: string; quantity: number; unit_price: number }[];
}): Promise<{ order_id: string; final_amount: number; order_status: string }> {
  const res = await fetch(`${API_BASE}/orders`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({ detail: 'Order placement failed' }));
    throw new Error(errorData.detail || 'Failed to place order');
  }
  return res.json();
}

export async function fetchOrders(): Promise<any[]> {
  const res = await fetch(`${API_BASE}/orders`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch orders');
  return res.json();
}

// === SUPPORT TICKETS API ===
export async function fetchSupportTickets(statusFilter?: string): Promise<SupportTicket[]> {
  const query = statusFilter ? `?status_filter=${encodeURIComponent(statusFilter)}` : '';
  const res = await fetch(`${API_BASE}/support/tickets${query}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch support tickets');
  return res.json();
}

export async function createSupportTicket(payload: {
  order_id?: string;
  issue_type: string;
  customer_message: string;
}): Promise<SupportTicket> {
  const res = await fetch(`${API_BASE}/support/tickets`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Failed to submit support ticket');
  return res.json();
}

export async function updateSupportTicket(ticketId: string, payload: {
  ticket_status?: string;
  resolution_guidance?: string;
}): Promise<SupportTicket> {
  const res = await fetch(`${API_BASE}/support/tickets/${ticketId}`, {
    method: 'PATCH',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Failed to update ticket status');
  return res.json();
}

// === AI COPILOT SERVICES API ===
export async function generateListing(seedText: string, categoryName?: string): Promise<AIListingResponse> {
  const res = await fetch(`${API_BASE}/ai/generate-listing`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify({ seed_text: seedText, category_name: categoryName || 'General' }),
  });
  if (!res.ok) throw new Error('Failed to generate AI listing');
  const data = await res.json();
  return {
    ...data,
    generated_title: data.title,
    tags: data.seo_tags,
    features: data.key_highlights
  };
}

export class ApiRequestError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiRequestError';
    this.status = status;
  }
}

async function parseAIError(res: Response, fallback: string): Promise<ApiRequestError> {
  let message = fallback;
  try {
    const data = await res.json();
    if (typeof data?.detail === 'string' && data.detail.trim()) {
      message = data.detail.trim();
    } else if (Array.isArray(data?.detail) && data.detail[0]?.msg) {
      message = data.detail[0].msg;
    } else if (typeof data?.message === 'string' && data.message.trim()) {
      message = data.message.trim();
    }
  } catch {
    if (res.status === 401) {
      message = 'Session expired or invalid token. Please log in again.';
    } else if (res.status === 403) {
      message = 'Access denied for this role.';
    } else if (res.status === 400 || res.status === 422) {
      message = 'Invalid request parameters.';
    } else if (res.status === 503) {
      message = 'AI service is temporarily unavailable. Please try again shortly.';
    } else if (res.status >= 500) {
      message = 'Internal AI service error. Please try again later.';
    }
  }
  return new ApiRequestError(message, res.status);
}

export async function sendAIChatMessage(
  question: string,
  sessionId?: string | null,
  orderId?: string | null
): Promise<ChatConversationResponse> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 35000);

  try {
    const payload = {
      question: question.trim(),
      session_id: sessionId || null,
      order_id: orderId?.trim() || null,
    };

    const res = await fetch(`${API_BASE}/ai/chat`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(payload),
      signal: controller.signal,
    });

    if (!res.ok) {
      throw await parseAIError(res, 'Failed to communicate with AI assistant.');
    }

    return res.json();
  } catch (err: any) {
    if (err instanceof ApiRequestError) throw err;
    if (err?.name === 'AbortError') {
      throw new ApiRequestError('AI service request timed out. Please try again shortly.', 503);
    }
    throw new ApiRequestError('AI service is temporarily unavailable. Please try again shortly.', 503);
  } finally {
    clearTimeout(timer);
  }
}

export async function fetchAIConversations(includeArchived = false): Promise<ChatConversationSummary[]> {
  const qs = includeArchived ? '?include_archived=true' : '';
  const res = await fetch(`${API_BASE}/ai/conversations${qs}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) {
    throw await parseAIError(res, 'Failed to load conversation history.');
  }
  const data = await res.json();
  const rawList: any[] = Array.isArray(data)
    ? data
    : Array.isArray(data?.sessions)
    ? data.sessions
    : Array.isArray(data?.conversations)
    ? data.conversations
    : Array.isArray(data?.items)
    ? data.items
    : [];

  return rawList.map((item) => ({
    session_id: String(item.session_id || item.id || ''),
    title: item.title || item.name || 'Conversation',
    created_at: item.created_at,
    updated_at: item.updated_at || item.last_message_at,
    is_archived: Boolean(item.is_archived),
    message_count: typeof item.message_count === 'number' ? item.message_count : undefined,
    role: item.role,
  })).filter((c) => Boolean(c.session_id));
}

export async function fetchAIConversationMessages(sessionId: string): Promise<ChatMessage[]> {
  const res = await fetch(`${API_BASE}/ai/conversations/${encodeURIComponent(sessionId)}/messages`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) {
    throw await parseAIError(res, 'Failed to load conversation messages.');
  }
  const data = await res.json();
  const rawMsgs: any[] = Array.isArray(data)
    ? data
    : Array.isArray(data?.messages)
    ? data.messages
    : Array.isArray(data?.items)
    ? data.items
    : [];

  return rawMsgs.map((m, idx) => ({
    id: m.id ? String(m.id) : `${sessionId}-${idx}`,
    role: (String(m.role || m.message_type || 'assistant').toLowerCase() === 'user' ? 'user' : 'assistant') as ChatMessage['role'],
    content: String(m.content || m.message || m.answer || m.question || ''),
    timestamp: m.created_at || m.timestamp,
    sources: Array.isArray(m.sources) ? m.sources : undefined,
    found_context: typeof m.found_context === 'boolean' ? m.found_context : undefined,
    retrieval_time: typeof m.retrieval_time === 'number' ? m.retrieval_time : undefined,
    generation_time: typeof m.generation_time === 'number' ? m.generation_time : undefined,
    response_time: typeof m.response_time === 'number' ? m.response_time : undefined,
  }));
}

export async function renameAIConversation(sessionId: string, title: string): Promise<any> {
  const res = await fetch(`${API_BASE}/ai/conversations/${encodeURIComponent(sessionId)}`, {
    method: 'PATCH',
    headers: getAuthHeaders(),
    body: JSON.stringify({ title: title.trim() }),
  });
  if (!res.ok) {
    throw await parseAIError(res, 'Failed to rename conversation.');
  }
  return res.json();
}

export async function archiveAIConversation(sessionId: string): Promise<any> {
  const res = await fetch(`${API_BASE}/ai/conversations/${encodeURIComponent(sessionId)}/archive`, {
    method: 'POST',
    headers: getAuthHeaders(),
  });
  if (!res.ok) {
    throw await parseAIError(res, 'Failed to archive conversation.');
  }
  return res.json();
}

export async function fetchPhase2RagHealth(): Promise<Phase2HealthStatus> {
  const res = await fetch(`${API_BASE}/ai/health`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) {
    throw await parseAIError(res, 'Failed to fetch AI service health.');
  }
  return res.json();
}

export async function sendShoppingAgentMessage(
  request: ShoppingAgentChatRequest
): Promise<ShoppingAgentChatResponse> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 70000);

  try {
    const isFresh = Boolean(request.new_conversation);
    const cleanSessionId = !isFresh && request.session_id ? request.session_id.trim() : null;
    const rawRagSessionId = !isFresh && request.rag_session_id ? request.rag_session_id.trim() : null;
    // Never forward the Shopping Agent catalog session_id inside rag_session_id
    const safeRagSessionId =
      rawRagSessionId && rawRagSessionId !== cleanSessionId ? rawRagSessionId : null;

    const permittedContext: Record<string, string> = {};
    if (request.context?.current_product_id) {
      permittedContext.current_product_id = String(request.context.current_product_id).trim();
    }
    if (request.context?.product_name) {
      permittedContext.product_name = String(request.context.product_name).trim();
    }

    const payload: Record<string, any> = {
      message: request.message.trim(),
      session_id: cleanSessionId,
      rag_session_id: safeRagSessionId,
      new_conversation: isFresh,
    };
    if (Object.keys(permittedContext).length > 0) {
      payload.context = permittedContext;
    }

    const res = await fetch(`${API_BASE}/shopping-agent/chat`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(payload),
      signal: controller.signal,
    });

    if (!res.ok) {
      throw await parseAIError(res, 'Unable to reach AI Shopping Agent.');
    }

    return res.json();
  } catch (err: any) {
    if (err instanceof ApiRequestError) throw err;
    if (err?.name === 'AbortError') {
      throw new ApiRequestError(
        'AI Shopping Agent request timed out. Please try again shortly.',
        503
      );
    }
    throw new ApiRequestError(
      'AI Shopping Agent is temporarily unavailable. Please try again shortly.',
      503
    );
  } finally {
    clearTimeout(timer);
  }
}

export async function askSellerAdvisor(sellerId: string, question: string): Promise<AISellerAdvisorResponse> {
  const res = await fetch(`${API_BASE}/ai/seller-advisor`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify({ seller_id: sellerId, question }),
  });
  if (!res.ok) {
    throw await parseAIError(res, 'Failed to query AI seller advisor');
  }
  const data = await res.json();
  return {
    ...data,
    advice_response: data.answer,
    data_source: data.data_source || 'Phase 2 Hybrid RAG (MySQL Store Analytics & Knowledge Base)',
  };
}

export async function fetchDemandForecast(storeId: string): Promise<DemandForecastItem[]> {
  const res = await fetch(`${API_BASE}/ai/demand-forecast/${storeId}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch demand forecast');
  const data = await res.json();
  return data.map((item: any) => ({
    ...item,
    product_id: item.sku,
    forecast_7d: item.predicted_7d_demand,
    estimated_days_of_supply: Math.round(item.current_stock / (item.predicted_7d_demand / 7 + 0.1)),
    risk_level: item.stockout_risk,
    recommendation: item.recommended_reorder > 0 ? `Reorder ${item.recommended_reorder} units` : 'Stock is healthy'
  }));
}

export async function queryRAGKnowledge(sellerId: string, query: string): Promise<RAGQueryResponse> {
  const res = await fetch(`${API_BASE}/ai/rag/query`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify({ seller_id: sellerId, query }),
  });
  if (!res.ok) {
    throw await parseAIError(res, 'Failed to query RAG knowledge base');
  }
  const data = await res.json();
  return {
    ...data,
    answer: data.response,
    citation: (data.retrieved_context || []).join('\n') || 'Phase 2 Hybrid RAG'
  };
}

// === ADMIN & GOVERNANCE API ===
export async function fetchAdminMetrics(): Promise<AdminMetrics> {
  const res = await fetch(`${API_BASE}/admin/metrics`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch admin metrics');
  return res.json();
}

export async function fetchFraudRadar(): Promise<FraudAlert[]> {
  const res = await fetch(`${API_BASE}/admin/fraud-radar`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch fraud radar alerts');
  return res.json();
}

export async function fetchAdminUsers(params?: { role_filter?: string; status_filter?: string; search?: string }): Promise<any[]> {
  const query = new URLSearchParams();
  if (params?.role_filter && params.role_filter !== 'all') query.append('role_filter', params.role_filter);
  if (params?.status_filter && params.status_filter !== 'all') query.append('status_filter', params.status_filter);
  if (params?.search) query.append('search', params.search);

  const res = await fetch(`${API_BASE}/admin/users?${query.toString()}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch user directory');
  return res.json();
}

export async function updateAdminUserStatus(userId: string, isActive: boolean): Promise<any> {
  const res = await fetch(`${API_BASE}/admin/users/${userId}/status`, {
    method: 'PATCH',
    headers: getAuthHeaders(),
    body: JSON.stringify({ is_active: isActive }),
  });
  if (!res.ok) throw new Error('Failed to update user status');
  return res.json();
}

export async function fetchAdminSellers(params?: { approval_status?: string; search?: string }): Promise<any[]> {
  const query = new URLSearchParams();
  if (params?.approval_status && params.approval_status !== 'all') query.append('approval_status', params.approval_status);
  if (params?.search) query.append('search', params.search);

  const res = await fetch(`${API_BASE}/admin/sellers?${query.toString()}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch seller governance directory');
  return res.json();
}

export async function updateAdminSellerApproval(sellerId: string, status: string): Promise<any> {
  const res = await fetch(`${API_BASE}/admin/sellers/${sellerId}/approval`, {
    method: 'PATCH',
    headers: getAuthHeaders(),
    body: JSON.stringify({ approval_status: status }),
  });
  if (!res.ok) throw new Error('Failed to update seller approval status');
  return res.json();
}

// === OPERATIONS LOGISTICS API ===
export async function fetchOperationsShipments(): Promise<any[]> {
  const res = await fetch(`${API_BASE}/operations/shipments`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch logistics shipments');
  return res.json();
}

export async function fetchOperationsInventory(): Promise<any[]> {
  const res = await fetch(`${API_BASE}/operations/inventory`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch inventory snapshots');
  return res.json();
}

// === CUSTOMER DELIVERY ADDRESSES API ===
export async function fetchCustomerAddresses(): Promise<any[]> {
  const res = await fetch(`${API_BASE}/customer/addresses`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to fetch saved delivery addresses');
  }
  return res.json();
}

export async function createCustomerAddress(payload: {
  recipient_name: string;
  phone_number: string;
  address_line1: string;
  address_line2?: string;
  city: string;
  state: string;
  postal_code: string;
  country?: string;
  is_default?: boolean;
}): Promise<any> {
  const res = await fetch(`${API_BASE}/customer/addresses`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to save delivery address');
  }
  return res.json();
}

export async function updateCustomerAddress(
  addressId: number,
  payload: Partial<{
    recipient_name: string;
    phone_number: string;
    address_line1: string;
    address_line2?: string;
    city: string;
    state: string;
    postal_code: string;
    country?: string;
    is_default?: boolean;
  }>
): Promise<any> {
  const res = await fetch(`${API_BASE}/customer/addresses/${addressId}`, {
    method: 'PUT',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to update delivery address');
  }
  return res.json();
}

export async function deleteCustomerAddress(addressId: number): Promise<void> {
  const res = await fetch(`${API_BASE}/customer/addresses/${addressId}`, {
    method: 'DELETE',
    headers: getAuthHeaders(),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to delete address');
  }
}

export async function setDefaultCustomerAddress(addressId: number): Promise<any> {
  const res = await fetch(`${API_BASE}/customer/addresses/${addressId}/default`, {
    method: 'PATCH',
    headers: getAuthHeaders(),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to set default address');
  }
  return res.json();
}

// === DATABASE-BACKED CART API ===
export async function fetchDBCart(): Promise<any> {
  const res = await fetch(`${API_BASE}/cart`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to fetch shopping cart');
  }
  return res.json();
}

export async function addDBItemToCart(payload: {
  product_id?: string;
  seller_product_id?: number;
  quantity?: number;
}): Promise<any> {
  const res = await fetch(`${API_BASE}/cart/items`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to add item to cart');
  }
  return res.json();
}

export async function updateDBCartItem(cartItemId: number, quantity: number): Promise<any> {
  const res = await fetch(`${API_BASE}/cart/items/${cartItemId}`, {
    method: 'PUT',
    headers: getAuthHeaders(),
    body: JSON.stringify({ quantity }),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to update cart item');
  }
  return res.json();
}

export async function removeDBCartItem(cartItemId: number): Promise<any> {
  const res = await fetch(`${API_BASE}/cart/items/${cartItemId}`, {
    method: 'DELETE',
    headers: getAuthHeaders(),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to remove item from cart');
  }
  return res.json();
}

export async function clearDBCart(): Promise<any> {
  const res = await fetch(`${API_BASE}/cart`, {
    method: 'DELETE',
    headers: getAuthHeaders(),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to clear shopping cart');
  }
  return res.json();
}

// === CHECKOUT SUMMARY & ORDER PLACEMENT API ===
export async function fetchCheckoutSummary(): Promise<any> {
  const res = await fetch(`${API_BASE}/checkout/summary`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Failed to calculate checkout summary');
  }
  return res.json();
}

export async function placeOrderReal(payload: {
  address_id?: number;
  recipient_name?: string;
  recipient_phone?: string;
  address_line1?: string;
  address_line2?: string;
  city?: string;
  state?: string;
  postal_code?: string;
  payment_method?: string;
  idempotency_key?: string;
}): Promise<any> {
  const authHeaders = getAuthHeaders();
  const headers: Record<string, string> = {
    ...authHeaders,
    ...(payload.idempotency_key ? { 'Idempotency-Key': payload.idempotency_key } : {}),
  };
  const res = await fetch(`${API_BASE}/checkout/place-order`, {
    method: 'POST',
    headers,
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw await parseResponseError(res, 'Order placement encountered an issue');
  }
  return res.json();
}

// === ADVANCED ADMIN ANALYTICS ===
export async function fetchAdminSalesTrend(days: number = 30): Promise<SalesTrendPoint[]> {
  const res = await fetch(`${API_BASE}/admin/analytics/sales-trend?days=${days}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch sales trend analytics');
  return res.json();
}

export async function fetchAdminOrderStatusDistribution(): Promise<OrderStatusDistributionItem[]> {
  const res = await fetch(`${API_BASE}/admin/analytics/order-status-distribution`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch order status distribution');
  return res.json();
}

export async function fetchAdminCategoryPerformance(limit: number = 10): Promise<CategoryPerformanceItem[]> {
  const res = await fetch(`${API_BASE}/admin/analytics/category-performance?limit=${limit}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch category performance');
  return res.json();
}

export async function fetchAdminTopSellers(limit: number = 10): Promise<TopSellerItem[]> {
  const res = await fetch(`${API_BASE}/admin/analytics/top-sellers?limit=${limit}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch top sellers');
  return res.json();
}

export async function fetchAdminRecentActivity(limit: number = 15): Promise<ActivityLogItem[]> {
  const res = await fetch(`${API_BASE}/admin/analytics/recent-activity?limit=${limit}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch platform activity logs');
  return res.json();
}

// === ADVANCED SELLER ANALYTICS ===
export async function fetchSellerOrderStatusDistribution(): Promise<SellerOrderStatusCount[]> {
  const res = await fetch(`${API_BASE}/sellers/me/order-status-distribution`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch seller order status distribution');
  return res.json();
}

export async function fetchSellerTopProducts(limit: number = 10): Promise<SellerTopProduct[]> {
  const res = await fetch(`${API_BASE}/sellers/me/top-products?limit=${limit}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch top selling products');
  return res.json();
}

export async function fetchSellerReviews(limit: number = 20): Promise<SellerCustomerReview[]> {
  const res = await fetch(`${API_BASE}/sellers/me/reviews?limit=${limit}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch customer reviews');
  return res.json();
}

// === ADVANCED OPERATIONS ANALYTICS ===
export async function fetchOperationsMetrics(): Promise<OperationsMetrics> {
  const res = await fetch(`${API_BASE}/operations/metrics`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch operations metrics');
  return res.json();
}

export async function fetchOperationsStatusDistribution(): Promise<OperationsStatusDistributionItem[]> {
  const res = await fetch(`${API_BASE}/operations/status-distribution`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch logistics status distribution');
  return res.json();
}

export async function fetchOperationsShipmentsPaged(params?: {
  status_filter?: string;
  search?: string;
  delayed_only?: boolean;
  limit?: number;
  offset?: number;
}): Promise<Shipment[]> {
  const query = new URLSearchParams();
  if (params?.status_filter && params.status_filter !== 'all') query.append('status_filter', params.status_filter);
  if (params?.search) query.append('search', params.search);
  if (params?.delayed_only) query.append('delayed_only', 'true');
  if (params?.limit) query.append('limit', params.limit.toString());
  if (params?.offset) query.append('offset', params.offset.toString());

  const res = await fetch(`${API_BASE}/operations/shipments?${query.toString()}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch shipments');
  return res.json();
}

export async function fetchOperationsInventoryPaged(params?: {
  search?: string;
  low_stock_only?: boolean;
  limit?: number;
  offset?: number;
}): Promise<InventorySnapshot[]> {
  const query = new URLSearchParams();
  if (params?.search) query.append('search', params.search);
  if (params?.low_stock_only) query.append('low_stock_only', 'true');
  if (params?.limit) query.append('limit', params.limit.toString());
  if (params?.offset) query.append('offset', params.offset.toString());

  const res = await fetch(`${API_BASE}/operations/inventory?${query.toString()}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch inventory snapshots');
  return res.json();
}

// === ADVANCED SUPPORT ANALYTICS ===
export async function fetchSupportMetrics(): Promise<SupportMetrics> {
  const res = await fetch(`${API_BASE}/support/metrics`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch support metrics');
  return res.json();
}

export async function fetchSupportTicketsFiltered(params?: {
  statusFilter?: string;
  issueTypeFilter?: string;
  priorityFilter?: string;
  search?: string;
  limit?: number;
  offset?: number;
}): Promise<SupportTicket[]> {
  const query = new URLSearchParams();
  if (params?.statusFilter && params.statusFilter !== 'all') query.append('status_filter', params.statusFilter);
  if (params?.issueTypeFilter && params.issueTypeFilter !== 'all') query.append('issue_type_filter', params.issueTypeFilter);
  if (params?.priorityFilter && params.priorityFilter !== 'all') query.append('priority_filter', params.priorityFilter);
  if (params?.search) query.append('search', params.search);
  if (params?.limit) query.append('limit', params.limit.toString());
  if (params?.offset) query.append('offset', params.offset.toString());

  const res = await fetch(`${API_BASE}/support/tickets?${query.toString()}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch support tickets');
  return res.json();
}

export async function fetchSupportCreationTrend(): Promise<SupportCreationTrendPoint[]> {
  const res = await fetch(`${API_BASE}/support/creation-trend`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch support ticket creation trend');
  return res.json();
}

// === NEW ADVANCED SELLER FINANCIALS ===
export async function fetchSellerFinancialAnalytics(): Promise<SellerFinancialAnalytics> {
  const res = await fetch(`${API_BASE}/sellers/me/financial-analytics`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch seller financial analytics');
  return res.json();
}

export async function fetchSellerSalesTrend(timeframe: string = 'daily'): Promise<SellerSalesTrendPoint[]> {
  const res = await fetch(`${API_BASE}/sellers/me/sales-trend?timeframe=${timeframe}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch seller sales trend');
  return res.json();
}

export async function fetchSellerCategoryPerformance(): Promise<SellerCategoryPerformanceItem[]> {
  const res = await fetch(`${API_BASE}/sellers/me/category-performance`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch seller category performance');
  return res.json();
}

export async function fetchSellerPaymentDistribution(): Promise<SellerPaymentMethodDistributionItem[]> {
  const res = await fetch(`${API_BASE}/sellers/me/payment-distribution`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch seller payment distribution');
  return res.json();
}

export async function fetchSellerTransactions(): Promise<SellerTransactionItem[]> {
  const res = await fetch(`${API_BASE}/sellers/me/transactions`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch seller transactions');
  return res.json();
}

// === NEW ADVANCED OPERATIONS ENDPOINTS ===
export async function fetchOperationsWarehouseDistribution(): Promise<OperationsWarehouseDistributionItem[]> {
  const res = await fetch(`${API_BASE}/operations/warehouse-distribution`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch warehouse distribution');
  return res.json();
}

export async function fetchOperationsDelayedShipments(limit: number = 50): Promise<Shipment[]> {
  const res = await fetch(`${API_BASE}/operations/delayed-shipments?limit=${limit}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch delayed shipments');
  return res.json();
}

// === NEW ADVANCED ADMIN FINANCIALS & GROWTH ===
export async function fetchAdminFinancialOverview(): Promise<AdminFinancialOverview> {
  const res = await fetch(`${API_BASE}/admin/analytics/financial-overview`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch admin financial overview');
  return res.json();
}

export async function fetchAdminPaymentStatusDistribution(): Promise<PaymentStatusDistributionItem[]> {
  const res = await fetch(`${API_BASE}/admin/analytics/payment-status-distribution`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch payment status distribution');
  return res.json();
}

export async function fetchAdminGrowthTrend(): Promise<PlatformGrowthPoint[]> {
  const res = await fetch(`${API_BASE}/admin/analytics/growth-trend`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch platform growth trend');
  return res.json();
}

export async function fetchAdminRecentTransactions(limit: number = 25): Promise<RecentTransactionItem[]> {
  const res = await fetch(`${API_BASE}/admin/analytics/recent-transactions?limit=${limit}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch recent transactions');
  return res.json();
}

// === SPRINT 0.4: ORDER MANAGEMENT, SHIPMENTS & COURIERS ===

export async function fetchSellerOrders(
  status?: string,
  search?: string,
  limit: number = 50,
  offset: number = 0
): Promise<SellerOrderDetail[]> {
  const params = new URLSearchParams();
  if (status && status !== 'ALL') params.append('status', status);
  if (search && search.trim()) params.append('search', search.trim());
  params.append('limit', limit.toString());
  params.append('offset', offset.toString());

  const res = await fetch(`${API_BASE}/orders/seller?${params.toString()}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw await parseResponseError(res, 'Failed to fetch seller orders');
  return res.json();
}

export async function fetchSingleSellerOrder(sellerOrderId: number): Promise<SellerOrderDetail> {
  const res = await fetch(`${API_BASE}/orders/seller/${sellerOrderId}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw await parseResponseError(res, 'Failed to fetch order details');
  return res.json();
}

export async function updateSellerOrderStatus(
  sellerOrderId: number,
  newStatus: string,
  notes?: string
): Promise<SellerOrderDetail> {
  const res = await fetch(`${API_BASE}/orders/seller/${sellerOrderId}/status`, {
    method: 'PATCH',
    headers: getAuthHeaders(),
    body: JSON.stringify({ new_status: newStatus, notes }),
  });
  if (!res.ok) throw await parseResponseError(res, 'Failed to update order status');
  return res.json();
}

export async function fetchReadyForPickupQueue(
  search?: string,
  limit: number = 50,
  offset: number = 0
): Promise<ReadyForPickupItem[]> {
  const params = new URLSearchParams();
  if (search && search.trim()) params.append('search', search.trim());
  params.append('limit', limit.toString());
  params.append('offset', offset.toString());

  const res = await fetch(`${API_BASE}/operations/ready-for-pickup?${params.toString()}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw await parseResponseError(res, 'Failed to fetch ready for pickup queue');
  return res.json();
}

export async function fetchCourierPartners(): Promise<CourierPartner[]> {
  const res = await fetch(`${API_BASE}/operations/courier-partners`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw await parseResponseError(res, 'Failed to fetch courier partners');
  return res.json();
}

export async function createOperationsShipment(
  payload: ShipmentCreatePayload
): Promise<ShipmentDetail> {
  const res = await fetch(`${API_BASE}/operations/shipments`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw await parseResponseError(res, 'Failed to create shipment');
  return res.json();
}

export async function fetchOperationsShipmentDetail(shipmentId: string): Promise<ShipmentDetail> {
  const res = await fetch(`${API_BASE}/operations/shipments/${shipmentId}`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw await parseResponseError(res, 'Failed to fetch shipment detail');
  return res.json();
}

export async function updateOperationsShipmentStatus(
  shipmentId: string,
  payload: ShipmentStatusUpdatePayload
): Promise<ShipmentDetail> {
  const res = await fetch(`${API_BASE}/operations/shipments/${shipmentId}/status`, {
    method: 'PATCH',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw await parseResponseError(res, 'Failed to update shipment status');
  return res.json();
}

export async function addShipmentTrackingEvent(
  shipmentId: string,
  status: string,
  location?: string,
  notes?: string
): Promise<ShipmentDetail> {
  const res = await fetch(`${API_BASE}/operations/shipments/${shipmentId}/events`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify({ status, location, notes }),
  });
  if (!res.ok) throw await parseResponseError(res, 'Failed to append tracking event');
  return res.json();
}

export async function fetchCustomerOrderTracking(orderId: string): Promise<CustomerOrderTracking> {
  const res = await fetch(`${API_BASE}/orders/${orderId}/tracking`, {
    headers: getAuthHeaders(),
  });
  if (!res.ok) throw await parseResponseError(res, 'Failed to fetch order tracking');
  return res.json();
}




