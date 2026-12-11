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
  inspectorPage,
  inspectorLimit,
  inspectorSortOrder,
  inspectorSearch,
  inspectorDeviceId,
  inspectorStartTime,
  inspectorEndTime,
}) {
  const [packets, setPackets] = useState([]);
  const [loadingPackets, setLoadingPackets] = useState(true);

  const [overviewTotal, setOverviewTotal] = useState(0);
  const [inspectorTotal, setInspectorTotal] = useState(0);

  const [overviewHasMore, setOverviewHasMore] = useState(false);
  const [inspectorHasMore, setInspectorHasMore] = useState(false);

  const [deviceIdsList, setDeviceIdsList] = useState([]);
  const [appIdsList, setAppIdsList] = useState([]);

  // Cursor stacks per view: index (page - 1) holds cursor used for that page
  const overviewCursorsRef = useRef([null]);
  const inspectorCursorsRef = useRef([null]);

  const overviewFilterKey = JSON.stringify([
    overviewLimit, overviewSortOrder, overviewSearch, overviewDeviceId,
    overviewStartTime, overviewEndTime, selectedAppId
  ]);
  const inspectorFilterKey = JSON.stringify([
    inspectorLimit, inspectorSortOrder, inspectorSearch, inspectorDeviceId,
    inspectorStartTime, inspectorEndTime
  ]);

  useEffect(() => {
    overviewCursorsRef.current = [null];
  }, [overviewFilterKey]);

  useEffect(() => {
    inspectorCursorsRef.current = [null];
  }, [inspectorFilterKey]);

  const fetchPackets = useCallback(async ({ background = false } = {}) => {
    if (!token) return;
    try {
      if (!background) {
        setLoadingPackets(true);
      }
      if (viewMode === 'overview') {
        const limit = overviewLimit;
        const cursor = overviewCursorsRef.current[overviewPage - 1] || null;

        const endVal = overviewEndTime && overviewEndTime.length === 16 ? `${overviewEndTime}:59` : overviewEndTime;
        const params = {
          limit,
          cursor: cursor || undefined,
          appId: selectedAppId !== 'All' ? selectedAppId : undefined,
          deviceId: overviewDeviceId !== 'All' ? overviewDeviceId : undefined,
          startTime: overviewStartTime && !isNaN(Date.parse(overviewStartTime)) ? new Date(overviewStartTime).toISOString() : undefined,
          endTime: endVal && !isNaN(Date.parse(endVal)) ? new Date(endVal).toISOString() : undefined,
          search: overviewSearch || undefined,
          sortOrder: overviewSortOrder,
        };

        const response = await api.get('/api/packets', { params });

        const records = response.data.records || [];
        const nextCursor = response.data.next_cursor || null;
        overviewCursorsRef.current[overviewPage] = nextCursor;
        setOverviewHasMore(Boolean(nextCursor));
        setOverviewTotal(response.data.total_count ?? response.data.count ?? records.length);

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
      } else if (viewMode === 'datalogger') {
        const cursor = inspectorCursorsRef.current[inspectorPage - 1] || null;
        const endVal = inspectorEndTime && inspectorEndTime.length === 16 ? `${inspectorEndTime}:59` : inspectorEndTime;
        const params = {
          limit: inspectorLimit,
          cursor: cursor || undefined,
          deviceId: inspectorDeviceId !== 'All' ? inspectorDeviceId : undefined,
          startTime: inspectorStartTime && !isNaN(Date.parse(inspectorStartTime)) ? new Date(inspectorStartTime).toISOString() : undefined,
          endTime: endVal && !isNaN(Date.parse(endVal)) ? new Date(endVal).toISOString() : undefined,
          sortOrder: inspectorSortOrder,
        };

        const response = await api.get('/api/packets/datalogger/processed', { params });
        const records = response.data.records || [];
        const nextCursor = response.data.next_cursor || null;
        inspectorCursorsRef.current[inspectorPage] = nextCursor;
        setInspectorHasMore(Boolean(nextCursor));
        setInspectorTotal(response.data.total_count ?? response.data.count ?? records.length);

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
      if (!background) {
        setLoadingPackets(false);
      }
    }
  }, [
    token, viewMode, overviewPage, overviewLimit, overviewSortField, overviewSortOrder,
    overviewSearch, overviewDeviceId, overviewStartTime, overviewEndTime, selectedAppId,
    inspectorPage, inspectorLimit, inspectorSortOrder, inspectorSearch,
    inspectorDeviceId, inspectorStartTime, inspectorEndTime,
  ]);

  const fetchDeviceIds = useCallback(async () => {
    if (!token) return;
    try {
      const response = await api.get('/api/packets/devices');
      setDeviceIdsList(response.data || []);
    } catch (error) {
      console.error('Error fetching unique device IDs:', error);
    }
  }, [token]);

  const fetchAppIds = useCallback(async () => {
    if (!token) return;
    try {
      const response = await api.get('/api/packets/apps');
      setAppIdsList(response.data || []);
    } catch (error) {
      console.error('Error fetching unique app IDs:', error);
    }
  }, [token]);

  useEffect(() => {
    if (token && (viewMode === 'overview' || viewMode === 'datalogger')) {
      fetchPackets();
    }
  }, [token, viewMode, fetchPackets]);

  useEffect(() => {
    if (token && (viewMode === 'overview' || viewMode === 'datalogger' || viewMode === 'export')) {
      fetchDeviceIds();
    }
  }, [token, viewMode, fetchDeviceIds]);

  useEffect(() => {
    if (token && (viewMode === 'overview' || viewMode === 'export')) {
      fetchAppIds();
    }
  }, [token, viewMode, fetchAppIds]);

  const fetchPacketsRef = useRef(fetchPackets);
  useEffect(() => {
    fetchPacketsRef.current = fetchPackets;
  });

  useEffect(() => {
    if (!token) return;
    const interval = setInterval(() => {
      if (document.hidden || !document.hasFocus()) return;
      if (viewMode === 'overview' || viewMode === 'datalogger') {
        fetchPacketsRef.current({ background: true });
      }
    }, 10000);
    return () => clearInterval(interval);
  }, [token, viewMode]);

  return {
    packets,
    loadingPackets,
    overviewTotal,
    inspectorTotal,
    overviewHasMore,
    inspectorHasMore,
    deviceIdsList,
    appIdsList,
    fetchPackets,
  };
}
