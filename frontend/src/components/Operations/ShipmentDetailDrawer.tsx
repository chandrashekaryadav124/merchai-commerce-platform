import React, { useEffect, useState } from 'react';
import {
  X,
  Truck,
  MapPin,
  Clock,
  ExternalLink,
  RefreshCw,
  PlusCircle,
  CheckCircle2,
  AlertCircle,
  Package,
  Store,
  User as UserIcon,
} from 'lucide-react';
import type { ShipmentDetail } from '../../types';
import {
  fetchOperationsShipmentDetail,
  updateOperationsShipmentStatus,
  addShipmentTrackingEvent,
} from '../../services/api';
import { StatusBadge } from '../common';

interface ShipmentDetailDrawerProps {
  shipmentId: string | null;
  onClose: () => void;
  onUpdated?: () => void;
}

const TRANSIT_STATUS_OPTIONS = [
  'READY_FOR_PICKUP',
  'PICKED_UP',
  'IN_TRANSIT',
  'OUT_FOR_DELIVERY',
  'DELIVERED',
  'DELAYED',
  'RETURNED',
  'CANCELLED',
];

const CHECKPOINT_PRESETS = [
  'ARRIVED_AT_HUB',
  'DEPARTED_HUB',
  'OUT_FOR_DELIVERY',
  'DELIVERY_ATTEMPTED',
  'DELIVERED',
];

export const ShipmentDetailDrawer: React.FC<ShipmentDetailDrawerProps> = ({
  shipmentId,
  onClose,
  onUpdated,
}) => {
  const [detail, setDetail] = useState<ShipmentDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  // Status update form state
  const [nextStatus, setNextStatus] = useState('IN_TRANSIT');
  const [statusLocation, setStatusLocation] = useState('');
  const [statusNotes, setStatusNotes] = useState('');
  const [updatingStatus, setUpdatingStatus] = useState(false);

  // Manual checkpoint event form state
  const [eventStatus, setEventStatus] = useState('ARRIVED_AT_HUB');
  const [eventLocation, setEventLocation] = useState('');
  const [eventNotes, setEventNotes] = useState('');
  const [addingEvent, setAddingEvent] = useState(false);

  const loadDetail = async (targetId: string) => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchOperationsShipmentDetail(targetId);
      setDetail(data);
      const current = (data.delivery_status || 'IN_TRANSIT').trim().toUpperCase().replace(/\s+/g, '_');
      if (TRANSIT_STATUS_OPTIONS.includes(current)) {
        setNextStatus(current);
      }
      setStatusLocation(data.delivery_city || '');
    } catch (err: any) {
      setError(err?.message || 'Unable to load shipment details.');
    } finally {
      setLoading(false);
    }
  };

  const activeDetail = detail && detail.shipment_id === shipmentId ? detail : null;
  const isFetchingDetail = loading || (Boolean(shipmentId) && !activeDetail && !error);

  useEffect(() => {
    if (!shipmentId) return;
    let active = true;
    const syncShipment = async () => {
      try {
        const data = await fetchOperationsShipmentDetail(shipmentId);
        if (!active) return;
        setDetail(data);
        setError(null);
        setFeedback(null);
        const current = (data.delivery_status || 'IN_TRANSIT').trim().toUpperCase().replace(/\s+/g, '_');
        if (TRANSIT_STATUS_OPTIONS.includes(current)) {
          setNextStatus(current);
        }
        setStatusLocation(data.delivery_city || '');
      } catch (err: any) {
        if (!active) return;
        setError(err?.message || 'Unable to load shipment details.');
      } finally {
        if (active) setLoading(false);
      }
    };
    void syncShipment();
    return () => {
      active = false;
    };
  }, [shipmentId]);

  if (!shipmentId) return null;

  const handleUpdateStatus = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail || updatingStatus) return;
    setUpdatingStatus(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await updateOperationsShipmentStatus(detail.shipment_id, {
        new_status: nextStatus,
        location: statusLocation.trim() || undefined,
        notes: statusNotes.trim() || undefined,
      });
      setDetail(updated);
      setStatusNotes('');
      setFeedback(`Shipment status updated to ${nextStatus} and checkpoint logged.`);
      onUpdated?.();
    } catch (err: any) {
      setError(err?.message || 'Failed to update shipment status.');
    } finally {
      setUpdatingStatus(false);
    }
  };

  const handleAddEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail || addingEvent) return;
    const cleanStatus = eventStatus.trim().toUpperCase();
    if (!cleanStatus) {
      setError('Checkpoint event status is required.');
      return;
    }
    setAddingEvent(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await addShipmentTrackingEvent(
        detail.shipment_id,
        cleanStatus,
        eventLocation.trim() || undefined,
        eventNotes.trim() || undefined
      );
      setDetail(updated);
      setEventLocation('');
      setEventNotes('');
      setFeedback(`Added checkpoint event "${cleanStatus}" to shipment timeline.`);
      onUpdated?.();
    } catch (err: any) {
      setError(err?.message || 'Failed to add tracking checkpoint event.');
    } finally {
      setAddingEvent(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Shipment details ${shipmentId}`}
      data-testid="operations-shipment-drawer"
      onKeyDown={(e) => {
        if (e.key === 'Escape') onClose();
      }}
      className="fixed inset-0 z-50 flex justify-end bg-slate-900/50 backdrop-blur-xs"
    >
      <div className="w-full max-w-2xl bg-white h-full shadow-2xl border-l border-slate-200 flex flex-col overflow-hidden">
        {/* Drawer Header */}
        <div className="px-6 py-4 bg-slate-900 text-white flex items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-amber-400 text-slate-950 flex items-center justify-center shrink-0">
              <Truck className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h3 className="text-sm font-bold font-mono truncate">{shipmentId}</h3>
                {detail?.delivery_status && (
                  <StatusBadge status={detail.delivery_status} size="sm" />
                )}
              </div>
              <p className="text-[11px] text-slate-300 truncate">
                Shipment Detail, Carrier Checkpoint Timeline & Manual Scan Controls
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={() => loadDetail(shipmentId)}
              disabled={loading}
              className="p-2 text-slate-300 hover:text-white hover:bg-white/10 rounded-lg transition cursor-pointer"
              title="Refresh shipment details"
              aria-label="Refresh shipment details"
            >
              <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-2 text-slate-300 hover:text-white hover:bg-white/10 rounded-lg transition cursor-pointer"
              title="Close drawer"
              aria-label="Close drawer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Drawer Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6 bg-slate-50/70">
          {error && (
            <div
              role="alert"
              className="p-3 bg-rose-50 border border-rose-200 rounded-xl text-rose-700 text-xs flex items-start gap-2"
            >
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          {feedback && (
            <div className="p-3 bg-emerald-50 border border-emerald-200 rounded-xl text-emerald-800 text-xs flex items-start gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{feedback}</span>
            </div>
          )}

          {isFetchingDetail ? (
            <div className="space-y-4">
              <div className="h-28 bg-white rounded-xl border border-slate-200 animate-pulse" />
              <div className="h-44 bg-white rounded-xl border border-slate-200 animate-pulse" />
            </div>
          ) : detail && detail.shipment_id === shipmentId ? (
            <>
              {/* Metadata Summary Card */}
              <div className="bg-white border border-slate-200 rounded-2xl p-4 shadow-2xs space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-100">
                  <div className="flex items-center gap-2 text-xs font-bold text-slate-900">
                    <Package className="w-4 h-4 text-indigo-600" />
                    <span>Order: {detail.order_id || 'Legacy Shipment'}</span>
                    {detail.seller_order_id != null && (
                      <span className="px-2 py-0.5 rounded bg-slate-100 font-mono text-[10px] text-slate-600">
                        SellerOrder #{detail.seller_order_id}
                      </span>
                    )}
                  </div>

                  {detail.tracking_url && (
                    <a
                      href={detail.tracking_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:underline"
                    >
                      <span>Carrier Tracking</span>
                      <ExternalLink className="w-3.5 h-3.5" />
                    </a>
                  )}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div className="space-y-1">
                    <span className="text-[10px] font-semibold uppercase text-slate-400">
                      Courier & Waybill
                    </span>
                    <p className="font-semibold text-slate-900">
                      {detail.courier_name || detail.shipping_method || 'Standard Carrier'}
                    </p>
                    <p className="font-mono text-[11px] text-slate-500">
                      {detail.tracking_number || 'No tracking number assigned'}
                    </p>
                  </div>

                  <div className="space-y-1">
                    <span className="text-[10px] font-semibold uppercase text-slate-400">
                      Route & Seller
                    </span>
                    <p className="font-semibold text-slate-900">
                      {detail.warehouse_city || 'Origin Hub'} → {detail.delivery_city || 'Destination'}
                    </p>
                    <p className="text-[11px] text-slate-500 flex items-center gap-1">
                      <Store className="w-3 h-3 text-slate-400" />
                      <span>{detail.seller_store_name || detail.seller_id || 'Catalog Fulfillment'}</span>
                    </p>
                  </div>

                  <div className="space-y-1">
                    <span className="text-[10px] font-semibold uppercase text-slate-400">
                      Delivery Schedule
                    </span>
                    <p className="text-slate-700">
                      Dispatched: <span className="font-mono">{detail.dispatch_date || 'N/A'}</span>
                    </p>
                    <p className="text-slate-700">
                      Expected: <span className="font-mono">{detail.expected_delivery_date || 'N/A'}</span>
                      {detail.actual_delivery_date && (
                        <>
                          {' '}· Actual: <span className="font-mono text-emerald-700">{detail.actual_delivery_date}</span>
                        </>
                      )}
                    </p>
                  </div>

                  <div className="space-y-1">
                    <span className="text-[10px] font-semibold uppercase text-slate-400">
                      Recipient (Masked)
                    </span>
                    <p className="text-slate-700 flex items-center gap-1">
                      <UserIcon className="w-3 h-3 text-slate-400" />
                      <span>{detail.recipient_name || 'Customer'}</span>
                      {detail.recipient_phone_masked && (
                        <span className="font-mono text-[11px] text-slate-500">
                          ({detail.recipient_phone_masked})
                        </span>
                      )}
                    </p>
                    {detail.shipping_address && (
                      <p className="text-[11px] text-slate-500 truncate" title={detail.shipping_address}>
                        {detail.shipping_address}
                      </p>
                    )}
                  </div>
                </div>
              </div>

              {/* Checkpoint History Timeline */}
              <div className="bg-white border border-slate-200 rounded-2xl p-4 shadow-2xs space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700 flex items-center gap-1.5">
                    <Clock className="w-4 h-4 text-indigo-600" />
                    <span>Checkpoint History Timeline ({detail.events?.length || 0})</span>
                  </h4>
                </div>

                {detail.events && detail.events.length > 0 ? (
                  <div className="space-y-3 pl-2 border-l-2 border-slate-200">
                    {detail.events.map((ev) => (
                      <div key={ev.event_id} className="relative pl-4 space-y-0.5">
                        <div className="absolute -left-[9px] top-1.5 w-2.5 h-2.5 rounded-full bg-indigo-600 ring-2 ring-white" />
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-bold text-xs text-slate-900">{ev.status}</span>
                          {ev.location && (
                            <span className="inline-flex items-center gap-1 text-[11px] text-slate-600">
                              <MapPin className="w-3 h-3 text-slate-400" />
                              <span>{ev.location}</span>
                            </span>
                          )}
                          <span className="text-[10px] font-mono text-slate-400 ml-auto">
                            {ev.created_at ? new Date(ev.created_at).toLocaleString() : ''}
                          </span>
                        </div>
                        {ev.notes && <p className="text-xs text-slate-600">{ev.notes}</p>}
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-xs text-slate-500 py-2">
                    No checkpoint scan events recorded yet for this shipment.
                  </p>
                )}
              </div>

              {/* Update Shipment Status Form */}
              <form
                onSubmit={handleUpdateStatus}
                className="bg-white border border-slate-200 rounded-2xl p-4 shadow-2xs space-y-3"
              >
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                  Update Shipment Transit Status
                </h4>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div>
                    <label
                      htmlFor="ops-status-select"
                      className="block text-[11px] font-semibold text-slate-600 mb-1"
                    >
                      New Transit Status
                    </label>
                    <select
                      id="ops-status-select"
                      value={nextStatus}
                      onChange={(e) => setNextStatus(e.target.value)}
                      className="w-full px-3 py-2 bg-slate-50 border border-slate-200 rounded-lg text-xs font-semibold text-slate-800"
                    >
                      {TRANSIT_STATUS_OPTIONS.map((st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor="ops-status-location"
                      className="block text-[11px] font-semibold text-slate-600 mb-1"
                    >
                      Hub / Scan Location
                    </label>
                    <input
                      id="ops-status-location"
                      type="text"
                      value={statusLocation}
                      onChange={(e) => setStatusLocation(e.target.value)}
                      placeholder="e.g. Bengaluru Sorting Hub"
                      className="w-full px-3 py-2 bg-slate-50 border border-slate-200 rounded-lg text-xs text-slate-800"
                    />
                  </div>
                </div>

                <div>
                  <label
                    htmlFor="ops-status-notes"
                    className="block text-[11px] font-semibold text-slate-600 mb-1"
                  >
                    Notes (Optional)
                  </label>
                  <input
                    id="ops-status-notes"
                    type="text"
                    value={statusNotes}
                    onChange={(e) => setStatusNotes(e.target.value)}
                    placeholder="Reason or carrier scan remarks..."
                    className="w-full px-3 py-2 bg-slate-50 border border-slate-200 rounded-lg text-xs text-slate-800"
                  />
                </div>

                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={updatingStatus}
                    className="px-4 py-2 bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white rounded-xl text-xs font-bold transition cursor-pointer"
                  >
                    {updatingStatus ? 'Updating Status...' : 'Update Transit Status'}
                  </button>
                </div>
              </form>

              {/* Add Manual Checkpoint Event Form */}
              <form
                onSubmit={handleAddEvent}
                className="bg-white border border-slate-200 rounded-2xl p-4 shadow-2xs space-y-3"
              >
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700 flex items-center gap-1.5">
                  <PlusCircle className="w-4 h-4 text-emerald-600" />
                  <span>Add Manual Tracking Checkpoint Event</span>
                </h4>

                <div className="flex flex-wrap gap-1.5">
                  {CHECKPOINT_PRESETS.map((preset) => (
                    <button
                      key={preset}
                      type="button"
                      onClick={() => setEventStatus(preset)}
                      className={`px-2 py-1 rounded-md text-[10px] font-semibold border transition cursor-pointer ${
                        eventStatus === preset
                          ? 'bg-indigo-50 text-indigo-700 border-indigo-300'
                          : 'bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100'
                      }`}
                    >
                      {preset}
                    </button>
                  ))}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div>
                    <label
                      htmlFor="ops-event-status"
                      className="block text-[11px] font-semibold text-slate-600 mb-1"
                    >
                      Checkpoint Event Code
                    </label>
                    <input
                      id="ops-event-status"
                      type="text"
                      value={eventStatus}
                      onChange={(e) => setEventStatus(e.target.value)}
                      placeholder="e.g. ARRIVED_AT_HUB"
                      className="w-full px-3 py-2 bg-slate-50 border border-slate-200 rounded-lg text-xs font-mono text-slate-800"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="ops-event-location"
                      className="block text-[11px] font-semibold text-slate-600 mb-1"
                    >
                      Checkpoint Location
                    </label>
                    <input
                      id="ops-event-location"
                      type="text"
                      value={eventLocation}
                      onChange={(e) => setEventLocation(e.target.value)}
                      placeholder="e.g. Hyderabad Transit Facility"
                      className="w-full px-3 py-2 bg-slate-50 border border-slate-200 rounded-lg text-xs text-slate-800"
                    />
                  </div>
                </div>

                <div>
                  <label
                    htmlFor="ops-event-notes"
                    className="block text-[11px] font-semibold text-slate-600 mb-1"
                  >
                    Checkpoint Notes
                  </label>
                  <input
                    id="ops-event-notes"
                    type="text"
                    value={eventNotes}
                    onChange={(e) => setEventNotes(e.target.value)}
                    placeholder="e.g. Bagged for linehaul dispatch"
                    className="w-full px-3 py-2 bg-slate-50 border border-slate-200 rounded-lg text-xs text-slate-800"
                  />
                </div>

                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={addingEvent || !eventStatus.trim()}
                    className="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white rounded-xl text-xs font-bold transition cursor-pointer"
                  >
                    {addingEvent ? 'Logging Checkpoint...' : 'Add Checkpoint Event'}
                  </button>
                </div>
              </form>
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
};
