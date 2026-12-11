import React from 'react';
import SensorCard from '../components/SensorCard';

const SENSOR_CATEGORIES = [
  'All', 'DataLogger'
];

const Overview = ({
  theme = 'dark',
  packets,
  statsPackets = [],
  loadingPackets,
  activeCategory,
  setActiveCategory,
  selectedAppId,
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
  deviceIdFilter,
  setDeviceIdFilter,
  selectedDeviceId,
  setSelectedDeviceId,
  startTime,
  setStartTime,
  endTime,
  setEndTime,
  deviceIdsList = [],
  tagRegistry = {}
}) => {
  // Quick Preset Helper (same as Data Export Center)
  const applyPreset = (hours) => {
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

  // Stats grid packets filtering using statsPackets (overall latest unfiltered by page)
  const filteredByApp = selectedAppId === 'All'
    ? statsPackets
    : statsPackets.filter(p => p.appId === selectedAppId);

  const latestBySensorType = Array.from(new Map(
    filteredByApp.map(p => [p.type, p])
  ).values());

  const filteredLatest = activeCategory === 'All'
    ? latestBySensorType
    : latestBySensorType.filter(p => p.type === activeCategory);

  // For the table feed, the server has already cursor-paginated and filtered
  const paginatedPackets = packets;

  return (
    <>
      {/* Category Filter Bar */}
      <div className="filter-bar">
        {SENSOR_CATEGORIES.map(cat => (
          <button
            key={cat}
            className={`filter-btn ${activeCategory === cat ? 'active' : ''}`}
            onClick={() => setActiveCategory(cat)}
          >
            {cat}
          </button>
        ))}
      </div>

      {/* Metrics Cards Grid */}
      {/* <div className="stats-grid">
        {filteredLatest.map(p => (
          <SensorCard
            key={p.id}
            type={p.type}
            data={p.displayData}
            lastUpdate={p.timestamp}
            onClick={() => setSelectedSensor(p)}
          />
        ))}
      </div> */}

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
                  style={{ background: 'var(--input-bg)', color: 'var(--text-main)', border: '1px solid var(--card-border)', padding: '6px 10px', borderRadius: '8px', fontSize: '0.8rem' }}
                >
                  <option value="timestamp">Timestamp</option>
                  <option value="type">Sensor Type</option>
                  <option value="deviceId">Device ID</option>
                </select>
                <button
                  onClick={() => setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc')}
                  style={{ background: 'var(--input-bg)', color: 'var(--text-main)', border: '1px solid var(--card-border)', padding: '6px 10px', borderRadius: '8px', fontSize: '0.8rem', cursor: 'pointer' }}
                >
                  {sortOrder === 'asc' ? '▲ Asc' : '▼ Desc'}
                </button>
              </div>
              <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                <span style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>Page:</span>
                <select
                  value={itemsPerPage}
                  onChange={(e) => setItemsPerPage(parseInt(e.target.value))}
                  style={{ background: 'var(--input-bg)', color: 'var(--text-main)', border: '1px solid var(--card-border)', padding: '6px 10px', borderRadius: '8px', fontSize: '0.8rem', outline: 'none' }}
                >
                  {[10, 20, 25, 50, 100].map(limit => (
                    <option key={limit} value={limit}>{limit} records</option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          {/* Date & Time + Device Filters Area (matching Data Export) */}
          <div className="overview-filter-bar" style={{ flexDirection: 'column', alignItems: 'stretch', gap: '12px' }}>
            <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' }}>
              {/* Device ID select dropdown */}
              <div className="filter-input-wrap" style={{ maxWidth: '300px' }}>
                <span style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', whiteSpace: 'nowrap' }}>Device:</span>
                <select
                  value={selectedDeviceId}
                  onChange={(e) => setSelectedDeviceId(e.target.value)}
                  style={{ background: 'var(--bg-base)', color: 'var(--text-main)', border: '1px solid var(--card-border)', padding: '6px 10px', borderRadius: '8px', fontSize: '0.8rem', outline: 'none', width: '100%' }}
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

              {/* Time Range Presets */}
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
                <span style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', whiteSpace: 'nowrap' }}>Time Range:</span>
                <button
                  type="button"
                  onClick={() => applyPreset(24)}
                  style={{ background: 'var(--input-bg)', border: '1px solid var(--card-border)', color: 'var(--text-main)', padding: '6px 12px', borderRadius: '8px', fontSize: '0.8rem', cursor: 'pointer' }}
                >
                  Last 24h
                </button>
                <button
                  type="button"
                  onClick={() => applyPreset(168)}
                  style={{ background: 'var(--input-bg)', border: '1px solid var(--card-border)', color: 'var(--text-main)', padding: '6px 12px', borderRadius: '8px', fontSize: '0.8rem', cursor: 'pointer' }}
                >
                  Last 7 Days
                </button>
                <button
                  type="button"
                  onClick={() => applyPreset(720)}
                  style={{ background: 'var(--input-bg)', border: '1px solid var(--card-border)', color: 'var(--text-main)', padding: '6px 12px', borderRadius: '8px', fontSize: '0.8rem', cursor: 'pointer' }}
                >
                  Last 30 Days
                </button>
                <button
                  type="button"
                  onClick={() => applyPreset(null)}
                  style={{ background: 'rgba(255, 107, 107, 0.1)', border: '1px solid rgba(255, 107, 107, 0.2)', color: '#FF6B6B', padding: '6px 12px', borderRadius: '8px', fontSize: '0.8rem', cursor: 'pointer', fontWeight: 600 }}
                >
                  All Time
                </button>
              </div>

              <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginLeft: 'auto' }}>
                Found: <strong>{totalRecords}</strong>
              </div>
            </div>

            {/* Start / End Datetime Pickers */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '12px', alignItems: 'end' }}>
              <div>
                <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-secondary)', marginBottom: '4px' }}>
                  Start Time:
                </label>
                <input
                  type="datetime-local"
                  value={startTime}
                  onChange={(e) => setStartTime(e.target.value)}
                  style={{
                    width: '100%',
                    background: 'var(--bg-base)',
                    color: 'var(--text-main)',
                    border: '1px solid var(--card-border)',
                    padding: '7px 10px',
                    borderRadius: '8px',
                    fontSize: '0.82rem',
                    outline: 'none',
                    colorScheme: theme === 'light' ? 'light' : 'dark'
                  }}
                />
              </div>
              <div>
                <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-secondary)', marginBottom: '4px' }}>
                  End Time:
                </label>
                <input
                  type="datetime-local"
                  value={endTime}
                  onChange={(e) => setEndTime(e.target.value)}
                  style={{
                    width: '100%',
                    background: 'var(--bg-base)',
                    color: 'var(--text-main)',
                    border: '1px solid var(--card-border)',
                    padding: '7px 10px',
                    borderRadius: '8px',
                    fontSize: '0.82rem',
                    outline: 'none',
                    colorScheme: theme === 'light' ? 'light' : 'dark'
                  }}
                />
              </div>

              {(selectedDeviceId !== 'All' || startTime || endTime) && (
                <div>
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedDeviceId('All');
                      setStartTime('');
                      setEndTime('');
                    }}
                    style={{ background: 'rgba(255, 60, 60, 0.1)', color: '#FF6B6B', border: '1px solid rgba(255, 60, 60, 0.2)', padding: '8px 14px', borderRadius: '8px', fontSize: '0.8rem', cursor: 'pointer', fontWeight: 600 }}
                  >
                    Reset Filters
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>

        {loadingPackets ? (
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
          <>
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
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '1.5rem', padding: '0 10px' }}>
              <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                Page <strong>{currentPage}</strong> ({paginatedPackets.length} shown)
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
          </>
        )}
      </section>
    </>
  );
};

export default Overview;
