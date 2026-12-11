import { useState, useEffect, useRef, useCallback } from 'react';
import api from '../api';

export function useSensorData({
  token,
  viewMode,
  overviewPage,
  overviewLimit,
  overviewSortField,
  overviewSortOrder,
  overviewSearch,
  overviewDeviceId,
  overviewStartTime,
  overviewEndTime,
  selectedAppId,
  activeCategory,
  inspectorPage,
  inspectorLimit,
  inspectorSortOrder,
  inspectorSearch,
  inspectorDeviceId,
  inspectorStartTime,
  inspectorEndTime,
  queuePage,
  queueStatusFilter,
  queueSortOrder,
  queueSearch,
}) {
  const [packets, setPackets] = useState([]);
  const [statsPackets, setStatsPackets] = useState([]);
  const [loadingPackets, setLoadingPackets] = useState(true);
  const [rawPackets, setRawPackets] = useState([]);
  const [queueLoading, setQueueLoading] = useState(false);

  const [overviewTotal, setOverviewTotal] = useState(0);
  const [inspectorTotal, setInspectorTotal] = useState(0);
  const [queueTotal, setQueueTotal] = useState(0);

  const [overviewHasMore, setOverviewHasMore] = useState(false);
  const [inspectorHasMore, setInspectorHasMore] = useState(false);
  const [queueHasMore, setQueueHasMore] = useState(false);

  const [deviceIdsList, setDeviceIdsList] = useState([]);

  // Cursor stacks per view: index (page - 1) holds cursor used for that page
  const overviewCursorsRef = useRef([null]);
  const inspectorCursorsRef = useRef([null]);
  const queueCursorsRef = useRef([null]);

  const overviewFilterKey = JSON.stringify([
    overviewLimit, overviewSortOrder, overviewSearch, overviewDeviceId,
    overviewStartTime, overviewEndTime, selectedAppId, activeCategory
  ]);
  const inspectorFilterKey = JSON.stringify([
    inspectorLimit, inspectorSortOrder, inspectorSearch, inspectorDeviceId,
    inspectorStartTime, inspectorEndTime
  ]);
  const queueFilterKey = JSON.stringify([queueStatusFilter, queueSortOrder, queueSearch]);

  useEffect(() => {
    overviewCursorsRef.current = [null];
  }, [overviewFilterKey]);

  useEffect(() => {
    inspectorCursorsRef.current = [null];
  }, [inspectorFilterKey]);

  useEffect(() => {
    queueCursorsRef.current = [null];
  }, [queueFilterKey]);

  const fetchPackets = useCallback(async () => {
    if (!token) return;
    try {
      setLoadingPackets(true);
      if (viewMode === 'overview' || viewMode === 'graph') {
        const limit = viewMode === 'graph' ? 100 : overviewLimit;
        const cursor = viewMode === 'graph' ? null : (overviewCursorsRef.current[overviewPage - 1] || null);

        const params = {
          limit,
          cursor: cursor || undefined,
          appId: selectedAppId !== 'All' ? selectedAppId : undefined,
          deviceId: overviewDeviceId !== 'All' ? overviewDeviceId : undefined,
          startTime: overviewStartTime && !isNaN(Date.parse(overviewStartTime)) ? new Date(overviewStartTime).toISOString() : undefined,
          endTime: overviewEndTime && !isNaN(Date.parse(overviewEndTime)) ? new Date(overviewEndTime).toISOString() : undefined,
          search: overviewSearch || undefined,
          sortOrder: overviewSortOrder,
        };

        const statsParams = { limit: 20, appId: selectedAppId !== 'All' ? selectedAppId : undefined };

        const [response, statsResponse] = await Promise.all([
          api.get('/api/packets', { params }),
          viewMode === 'overview' ? api.get('/api/packets', { params: statsParams }) : Promise.resolve({ data: { records: [] } }),
        ]);

        const records = response.data.records || [];
        const nextCursor = response.data.next_cursor || null;
        if (viewMode === 'overview') {
          overviewCursorsRef.current[overviewPage] = nextCursor;
          setOverviewHasMore(Boolean(nextCursor));
          setOverviewTotal(records.length);
        }

        const statsRecords = statsResponse.data.records || [];

        const mapPacket = (pkt) => {
          const ts = pkt.recorded_at || pkt.timestamp || pkt.uploaded_at;
          return {
            ...pkt,
            id: `${pkt.device_id}|${pkt.sk}`,
            appId: pkt.app_id || pkt.appId || 'Unknown',
            type: 'DataLogger',
            displayData: {
              appId: pkt.app_id || pkt.appId || 'Unknown',
              deviceId: pkt.device_id,
              packetId: pkt.packet_id_num,
              totalPackets: pkt.total_packets,
              pointsCount: pkt.points_count,
              tsSource: pkt.ts_source,
              s3RawKey: pkt.s3_raw_key,
              recordedAt: pkt.recorded_at,
              uploadedAt: pkt.uploaded_at,
            },
            timestamp: ts,
          };
        };

        setPackets(records.map(mapPacket));
        if (viewMode === 'overview') setStatsPackets(statsRecords.map(mapPacket));
      } else if (viewMode === 'datalogger') {
        const cursor = inspectorCursorsRef.current[inspectorPage - 1] || null;
        const params = {
          limit: inspectorLimit,
          cursor: cursor || undefined,
          deviceId: inspectorDeviceId !== 'All' ? inspectorDeviceId : undefined,
          startTime: inspectorStartTime && !isNaN(Date.parse(inspectorStartTime)) ? new Date(inspectorStartTime).toISOString() : undefined,
          endTime: inspectorEndTime && !isNaN(Date.parse(inspectorEndTime)) ? new Date(inspectorEndTime).toISOString() : undefined,
          sortOrder: inspectorSortOrder,
        };

        const response = await api.get('/api/packets/datalogger/processed', { params });
        const records = response.data.records || [];
        const nextCursor = response.data.next_cursor || null;
        inspectorCursorsRef.current[inspectorPage] = nextCursor;
        setInspectorHasMore(Boolean(nextCursor));
        setInspectorTotal(records.length);

        const dlPackets = records.map((pkt) => ({
          id: `${pkt.device_id}|${pkt.sk}`,
          sk: pkt.sk,
          appId: pkt.app_id || pkt.appId || 'Unknown',
          type: 'DataLogger',
          displayData: {
            appId: pkt.app_id || pkt.appId,
            deviceId: pkt.device_id,
            packetId: pkt.packet_id_num,
            totalPackets: pkt.total_packets,
            pointsCount: pkt.points_count,
            s3RawKey: pkt.s3_raw_key,
            points: pkt.points ? pkt.points.map((pt) => ({ x: pt.x, y: pt.y, z: pt.z })) : [],
          },
          timestamp: pkt.recorded_at || pkt.timestamp,
        }));

        setPackets(dlPackets);
      }
    } catch (error) {
      console.error('Error fetching telemetry packets:', error);
    } finally {
      setLoadingPackets(false);
    }
  }, [
    token, viewMode, overviewPage, overviewLimit, overviewSortField, overviewSortOrder,
    overviewSearch, overviewDeviceId, overviewStartTime, overviewEndTime, selectedAppId,
    activeCategory, inspectorPage, inspectorLimit, inspectorSortOrder, inspectorSearch,
    inspectorDeviceId, inspectorStartTime, inspectorEndTime,
  ]);

  const fetchRawPackets = useCallback(async () => {
    if (!token || viewMode !== 'queue') return;
    try {
      setQueueLoading(true);
      const cursor = queueCursorsRef.current[queuePage - 1] || null;
      const params = {
        limit: 10,
        cursor: cursor || undefined,
        status: queueStatusFilter !== 'All' ? queueStatusFilter : undefined,
        search: queueSearch || undefined,
        sortOrder: queueSortOrder,
      };
      const response = await api.get('/api/packets/datalogger/raw', { params });
      const records = response.data.records || [];
      const nextCursor = response.data.next_cursor || null;
      queueCursorsRef.current[queuePage] = nextCursor;
      setQueueHasMore(Boolean(nextCursor));
      setRawPackets(records);
      setQueueTotal(records.length);
    } catch (error) {
      console.error('Error fetching raw packets:', error);
    } finally {
      setQueueLoading(false);
    }
  }, [token, viewMode, queuePage, queueStatusFilter, queueSortOrder, queueSearch]);

  const fetchDeviceIds = useCallback(async () => {
    if (!token) return;
    try {
      const response = await api.get('/api/packets/devices');
      setDeviceIdsList(response.data || []);
    } catch (error) {
      console.error('Error fetching unique device IDs:', error);
    }
  }, [token]);

  useEffect(() => {
    if (token && (viewMode === 'overview' || viewMode === 'graph' || viewMode === 'datalogger')) {
      fetchPackets();
    }
  }, [token, viewMode, fetchPackets]);

  useEffect(() => {
    if (token && viewMode === 'queue') {
      fetchRawPackets();
    }
  }, [token, viewMode, fetchRawPackets]);

  useEffect(() => {
    if (token && (viewMode === 'overview' || viewMode === 'datalogger' || viewMode === 'export')) {
      fetchDeviceIds();
    }
  }, [token, viewMode, fetchDeviceIds]);

  const fetchPacketsRef = useRef(fetchPackets);
  const fetchRawPacketsRef = useRef(fetchRawPackets);
  useEffect(() => {
    fetchPacketsRef.current = fetchPackets;
    fetchRawPacketsRef.current = fetchRawPackets;
  });

  useEffect(() => {
    if (!token) return;
    const interval = setInterval(() => {
      if (document.hidden || !document.hasFocus()) return;
      if (viewMode === 'overview' || viewMode === 'graph' || viewMode === 'datalogger') {
        fetchPacketsRef.current();
      } else if (viewMode === 'queue') {
        fetchRawPacketsRef.current();
      }
    }, 10000);
    return () => clearInterval(interval);
  }, [token, viewMode]);

  return {
    packets,
    statsPackets,
    loadingPackets,
    rawPackets,
    queueLoading,
    setQueueLoading,
    overviewTotal,
    inspectorTotal,
    queueTotal,
    overviewHasMore,
    inspectorHasMore,
    queueHasMore,
    deviceIdsList,
    fetchPackets,
    fetchRawPackets,
  };
}
