import React from 'react';
import api from '../api';

const QueueMonitor = ({
  apiUrl,
  token,
  rawPackets,
  fetchRawPackets,
  queueLoading,
  setQueueLoading,
  showNotification,
  currentPage,
  setCurrentPage,
  totalRecords,
  hasMore = false,
  itemsPerPage,
  queueSearch,
  setQueueSearch,
  queueStatusFilter,
  setQueueStatusFilter,
  queueSortOrder,
  setQueueSortOrder
}) => {

  const handleReprocessPacket = async (packetId) => {
    try {
      if (setQueueLoading) setQueueLoading(true);
      await api.post(`/api/packets/datalogger/${packetId}/reprocess`);
      showNotification('success', `Raw packet #${packetId} re-enqueued successfully.`);
      await fetchRawPackets();
    } catch (error) {
      showNotification('error', `Failed to re-enqueue raw packet #${packetId}.`);
    } finally {
      if (setQueueLoading) setQueueLoading(false);
    }
  };

  const getRawPacketMeta = (record) => {
    const meta = record?.metadata || {};
    if (record?.s3_key || record?.job_id) {
      return {
        deviceId: meta.device_id || 'Batch',
        appId: meta.app_id || meta.source || 'aws-ingest',
        packetId: record.packet_count ?? meta.count_hint ?? '--',
      };
    }
    try {
      const payload = record?.payload;
      const pkt = Array.isArray(payload) ? payload[0] : payload;
      const dataWrapper = pkt?.data || pkt || {};
      const innerData = dataWrapper?.data || dataWrapper || {};
      return {
        deviceId: innerData?.deviceId || 'N/A',
        appId: innerData?.appId || 'N/A',
        packetId: innerData?.packetId !== undefined ? innerData.packetId : 'N/A',
      };
    } catch (e) {
      return { deviceId: 'Error', appId: 'Error', packetId: 'Error' };
    }
  };

  const paginated = rawPackets;

  return (
    <div className="admin-view glassmorphism">
      {/* Filter and Search Bar */}
      <div className="section-header" style={{ flexWrap: 'wrap', gap: '15px' }}>
        <div style={{ display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap', flex: 1 }}>
          {/* Search */}
          <div className="form-group" style={{ margin: 0, minWidth: '240px' }}>
            <input
              type="text"
              placeholder="Search ID..."
              value={queueSearch}
              onChange={(e) => setQueueSearch(e.target.value)}
              style={{ padding: '8px 14px', borderRadius: '100px' }}
            />
          </div>
          
          {/* Status Filter */}
          <div style={{ display: 'flex', gap: '6px' }}>
            {['All', 'pending', 'processed', 'failed'].map(statusVal => (
              <button
                key={statusVal}
                onClick={() => setQueueStatusFilter(statusVal)}
                className={`filter-btn ${queueStatusFilter === statusVal ? 'active' : ''}`}
                style={{ padding: '6px 14px', fontSize: '0.8rem' }}
              >
                {statusVal.toUpperCase()}
              </button>
            ))}
          </div>
        </div>

        {/* Sort Order Selector */}
        <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
          <span className="selector-label">Sort:</span>
          <select
            value={queueSortOrder}
            onChange={(e) => setQueueSortOrder(e.target.value)}
            className="app-id-select"
            style={{ background: 'var(--bg-sidebar)', border: '1px solid var(--card-border)', padding: '6px 12px', borderRadius: '100px' }}
          >
            <option value="desc">Newest First</option>
            <option value="asc">Oldest First</option>
          </select>
          
          <button onClick={fetchRawPackets} className="btn-secondary" style={{ padding: '8px 12px', borderRadius: '100px', fontSize: '0.8rem' }}>
            Refresh
          </button>
        </div>
      </div>

      {queueLoading && rawPackets.length === 0 ? (
        <div className="telemetry-loading">
          <div className="loader"></div>
          <p>Loading queue...</p>
        </div>
      ) : rawPackets.length === 0 ? (
        <div className="empty-state">
          <div className="empty-icon">
            <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
              <polyline points="22 12 16 12 14 15 10 15 8 12 2 12" />
              <path d="M5.45 5.11L2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z" />
            </svg>
          </div>
          <h3>Queue Empty</h3>
          <p>No raw telemetry packets detected. Start simulator.</p>
        </div>
      ) : (
        <div className="table-container">
          <table className="custom-table">
            <thead>
              <tr>
                <th>PACKET ID</th>
                <th>NODE</th>
                <th>SESSION</th>
                <th>SEQ</th>
                <th>INGESTED</th>
                <th>INDEXED</th>
                <th>STATUS</th>
                <th>ACTION</th>
              </tr>
            </thead>
            <tbody>
              {paginated.length === 0 ? (
                <tr>
                  <td colSpan="8" style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-secondary)' }}>
                    No packets match the filter criteria.
                  </td>
                </tr>
              ) : (
                paginated.map(p => {
                  const meta = getRawPacketMeta(p);
                  const jobId = p.job_id || p.id;
                  return (
                    <tr key={jobId} className="table-row-hover">
                      <td style={{ fontFamily: 'monospace', fontWeight: 700 }} title={jobId}>#{String(jobId).slice(0, 8)}</td>
                      <td>
                        <span style={{
                          background: 'rgba(255,255,255,0.05)',
                          padding: '4px 8px',
                          borderRadius: '6px',
                          fontSize: '0.8rem',
                          fontWeight: 600
                        }}>
                          {meta.deviceId}
                        </span>
                      </td>
                      <td style={{ fontFamily: 'monospace', color: 'var(--text-secondary)', fontSize: '0.8rem' }}>
                        {meta.appId.substring(0, 14)}...
                      </td>
                      <td style={{ fontWeight: 600 }}>{meta.packetId}</td>
                      <td className="timestamp-cell">{new Date(p.created_at).toLocaleString()}</td>
                      <td className="timestamp-cell">
                        {p.processed_at ? new Date(p.processed_at).toLocaleString() : '--'}
                      </td>
                      <td>
                        <span className={`status-badge-mini ${p.status}`}>
                          {p.status}
                        </span>
                      </td>
                      <td>
                        {p.status !== 'processed' ? (
                          <button
                            onClick={() => handleReprocessPacket(p.id)}
                            className="btn-promote"
                            disabled={queueLoading}
                            style={{ padding: '4px 10px', fontSize: '0.72rem' }}
                          >
                            Re-enqueue
                          </button>
                        ) : (
                          <span style={{ color: 'var(--accent-green)', fontSize: '0.85rem', fontWeight: 600 }}>Indexed</span>
                        )}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
          
          {/* Pagination Controls */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '1.5rem', padding: '0 10px' }}>
            <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
              Page <strong>{currentPage}</strong> ({paginated.length} jobs shown)
            </div>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button
                className="btn-pagination"
                disabled={currentPage <= 1}
                onClick={() => setCurrentPage(prev => Math.max(prev - 1, 1))}
              >
                Previous
              </button>
              <button
                className="btn-pagination"
                disabled={!hasMore}
                onClick={() => setCurrentPage(prev => prev + 1)}
              >
                Next
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default QueueMonitor;
