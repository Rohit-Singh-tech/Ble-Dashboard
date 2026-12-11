import React, { useState } from 'react';

const Overview = ({
  theme = 'dark',
  packets,
  loadingPackets,
  selectedAppId,
  setSelectedAppId,
  setSelectedSensor,
  currentPage,
  setCurrentPage,
  totalRecords,
  hasMore = false,
  itemsPerPage,
  setItemsPerPage,
  sortField,
  setSortField,
  sortOrder,
  setSortOrder,
  selectedDeviceId,
  setSelectedDeviceId,
  startTime,
  setStartTime,
  endTime,
  setEndTime,
  deviceIdsList = [],
  tagRegistry = {}
}) => {
  const [activePreset, setActivePreset] = useState('all');

  // Quick Preset Helper (matching Data Export Center)
  const applyPreset = (hours, presetKey) => {
    setActivePreset(presetKey);
    if (!hours) {
      setStartTime('');
      setEndTime('');
      return;
    }
    const end = new Date();
    const start = new Date(end.getTime() - hours * 60 * 60 * 1000);

    const formatLocal = (d) => {
      const pad = (n) => (n < 10 ? '0' + n : n);
      return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
    };

    setStartTime(formatLocal(start));
    setEndTime(formatLocal(end));
  };

  const handleResetFilters = () => {
    setSelectedDeviceId('All');
    if (setSelectedAppId) setSelectedAppId('All');
    setStartTime('');
    setEndTime('');
    setActivePreset('all');
  };

  const hasActiveFilters =
    selectedDeviceId !== 'All' ||
    (selectedAppId && selectedAppId !== 'All') ||
    Boolean(startTime) ||
    Boolean(endTime);

  const effectivePreset = !startTime && !endTime ? 'all' : activePreset;

  // For the table feed, the server has already cursor-paginated and filtered
  const paginatedPackets = packets;
  const totalPages = Math.max(1, Math.ceil((totalRecords || 0) / itemsPerPage));
  const startRow = paginatedPackets.length === 0 ? 0 : (currentPage - 1) * itemsPerPage + 1;
  const endRow = paginatedPackets.length === 0 ? 0 : (currentPage - 1) * itemsPerPage + paginatedPackets.length;

  return (
    <>
      {/* Recents Table Feed */}
      <section className="data-section">
        <div className="section-header overview-section-header">
          <div className="overview-header-row">
            <div>
              <h3 style={{ margin: 0 }}>Telemetry Feed</h3>
              <span className="helper-text">Live logs</span>
            </div>
            <div className="overview-controls-group">
              <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                <span style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>Sort:</span>
                <select
                  value={sortField}
                  onChange={(e) => setSortField(e.target.value)}
                  className="overview-control-input"
                >
                  <option value="timestamp">Timestamp</option>
                  <option value="type">Sensor Type</option>
                  <option value="deviceId">Device ID</option>
                </select>
                <button
                  type="button"
                  onClick={() => setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc')}
                  className="overview-control-input"
                  style={{ cursor: 'pointer', fontWeight: 600 }}
                >
                  {sortOrder === 'asc' ? '▲ Asc' : '▼ Desc'}
                </button>
              </div>
              <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                <span style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>Page:</span>
                <select
                  value={itemsPerPage}
                  onChange={(e) => setItemsPerPage(parseInt(e.target.value))}
                  className="overview-control-input"
                >
                  {[10, 20, 25, 50, 100].map(limit => (
                    <option key={limit} value={limit}>{limit} records</option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          {/* Single-Row Modern Filter Toolbar */}
          <div className="overview-filter-bar">
            <div className="overview-filter-control">
              <span className="overview-filter-label">Device</span>
              <select
                value={selectedDeviceId}
                onChange={(e) => setSelectedDeviceId(e.target.value)}
                className="overview-control-input"
                style={{ minWidth: '130px', maxWidth: '190px' }}
              >
                <option value="All">All Devices</option>
                {deviceIdsList.map(id => {
                  const tag = tagRegistry[id];
                  const label = tag ? `Device #${id} (${tag.name})` : `Device #${id}`;
                  return (
                    <option key={id} value={id}>{label}</option>
                  );
                })}
              </select>
            </div>

            <div className="overview-filter-control">
              <span className="overview-filter-label">Range</span>
              <div className="overview-preset-group" role="group" aria-label="Time Range Presets">
                <button
                  type="button"
                  onClick={() => applyPreset(24, '24h')}
                  className={`overview-preset-btn ${effectivePreset === '24h' ? 'active' : ''}`}
                >
                  Last 24h
                </button>
                <button
                  type="button"
                  onClick={() => applyPreset(168, '7d')}
                  className={`overview-preset-btn ${effectivePreset === '7d' ? 'active' : ''}`}
                >
                  Last 7 Days
                </button>
                <button
                  type="button"
                  onClick={() => applyPreset(720, '30d')}
                  className={`overview-preset-btn ${effectivePreset === '30d' ? 'active' : ''}`}
                >
                  Last 30 Days
                </button>
                <button
                  type="button"
                  onClick={() => applyPreset(null, 'all')}
                  className={`overview-preset-btn ${effectivePreset === 'all' ? 'active' : ''}`}
                >
                  All Time
                </button>
              </div>
            </div>

            <div className="overview-filter-control">
              <span className="overview-filter-label">Start</span>
              <input
                type="datetime-local"
                value={startTime}
                onChange={(e) => {
                  setActivePreset('custom');
                  setStartTime(e.target.value);
                }}
                className="overview-control-input"
                style={{ colorScheme: theme === 'light' ? 'light' : 'dark', width: '176px' }}
              />
            </div>

            <div className="overview-filter-control">
              <span className="overview-filter-label">End</span>
              <input
                type="datetime-local"
                value={endTime}
                onChange={(e) => {
                  setActivePreset('custom');
                  setEndTime(e.target.value);
                }}
                className="overview-control-input"
                style={{ colorScheme: theme === 'light' ? 'light' : 'dark', width: '176px' }}
              />
            </div>

            {hasActiveFilters && (
              <button
                type="button"
                onClick={handleResetFilters}
                className="overview-reset-btn"
              >
                Reset
              </button>
            )}

            <div className="overview-found-badge" title="Total matching packets in database">
              <span>Found:</span>
              <strong>{(totalRecords ?? 0).toLocaleString()}</strong>
            </div>
          </div>
        </div>

        {loadingPackets && packets.length === 0 ? (
          <div className="telemetry-loading">
            <div className="loader"></div>
            <p>Synchronizing sensor registry...</p>
          </div>
        ) : packets.length === 0 ? (
          <div className="empty-state">
            <div className="empty-icon">
              <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
                <path d="M5 12.55a11 11 0 0 1 14.08 0M1.42 9a16 16 0 0 1 21.16 0M8.58 16.14a5 5 0 0 1 6.84 0M12 20h.01" />
              </svg>
            </div>
            <h3>No Telemetry Packets Detected</h3>
            <p>Initiate BLE data transmission from the sensor nodes or adjust your date/device filters.</p>
          </div>
        ) : (
          <div style={{ opacity: loadingPackets ? 0.65 : 1, transition: 'opacity 0.15s ease' }}>
            <div className="table-container">
              <table className="custom-table">
                <thead>
                  <tr>
                    <th>TIME</th>
                    <th>TYPE</th>
                    <th>SOURCE ID</th>
                    <th>READINGS</th>
                    <th>INSPECT</th>
                  </tr>
                </thead>
                <tbody>
                  {paginatedPackets.map(pkt => (
                    <tr key={pkt.id} className="table-row-hover">
                      <td className="timestamp-cell">{new Date(pkt.timestamp).toLocaleTimeString()}</td>
                      <td>
                        <span className={`sensor-tag ${pkt.type.toLowerCase().replace(' ', '-')}`}>
                          {pkt.type}
                        </span>
                      </td>
                      <td className="app-id-cell">{pkt.appId.substring(0, 12)}...</td>
                      <td className="readings-cell">
                        {pkt.type === 'SHT40' && `Temperature: ${pkt.displayData?.temperature}°C | Humidity: ${pkt.displayData?.humidity}% | THI: ${(0.8 * (parseFloat(pkt.displayData?.temperature) || 0) + ((parseFloat(pkt.displayData?.humidity) || 0) / 100) * ((parseFloat(pkt.displayData?.temperature) || 0) - 14.4) + 46.4).toFixed(1)}`}
                        {pkt.type === 'Soil Sensor' && `Moisture: ${pkt.displayData?.moisture}% | Temperature: ${pkt.displayData?.temperature}°C`}
                        {pkt.type === 'sen66' && `CO2: ${pkt.displayData?.co2} ppm | PM2.5: ${pkt.displayData?.pm25} μg/m³`}
                        {pkt.type === 'Lux Sensor' && `Illuminance: ${pkt.displayData?.lux} lx`}
                        {pkt.type === 'Ammonia Sensor' && `Ammonia: ${pkt.displayData?.ammonia} ppm`}
                        {pkt.type === 'DataLogger' && (() => {
                          const deviceId = pkt.displayData?.deviceId;
                          const tag = tagRegistry[deviceId];
                          if (tag) {
                            return `${tag.name} (${tag.breed}) | Sequence #${pkt.displayData?.packetId}`;
                          }
                          return `Device #${deviceId} | Sequence #${pkt.displayData?.packetId}`;
                        })()}
                        {pkt.type === 'Unknown' && `Raw Data Payload Ingested`}
                      </td>
                      <td>
                        <button
                          className="btn-detail-link"
                          onClick={() => setSelectedSensor(pkt)}
                        >
                          Inspect Telemetry
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Pagination Controls */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '1.5rem', padding: '0 10px', flexWrap: 'wrap', gap: '10px' }}>
              <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                Page <strong>{currentPage}</strong> of <strong>{totalPages}</strong> (Showing {startRow.toLocaleString()}–{endRow.toLocaleString()} of {(totalRecords ?? 0).toLocaleString()} • {itemsPerPage} per page)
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
                  disabled={!hasMore || currentPage >= totalPages}
                  onClick={() => setCurrentPage(prev => prev + 1)}
                >
                  Next
                </button>
              </div>
            </div>
          </div>
        )}
      </section>
    </>
  );
};

export default Overview;
