import axios from 'axios';

export const PRIMARY_URL =
  import.meta.env.VITE_API_URL || 'https://pfo7aw3g62.execute-api.ap-south-1.amazonaws.com';

const api = axios.create({
  baseURL: PRIMARY_URL,
  timeout: 30000,
});

// Request Interceptor: Automatically inject Authorization token if available
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

/**
 * Trigger asynchronous CSV export on AWS, poll /api/jobs/EXPORT/{job_id},
 * and download the generated CSV directly from the S3 Presigned GET URL.
 */
export const downloadCsvExport = async (params = {}) => {
  const mode = params.exportType === 'samples' ? 'points' : 'headers';
  const payload = {
    device_id: params.deviceId || 'All',
    app_id: params.appId || 'All',
    start_time: params.startTime || null,
    end_time: params.endTime || null,
    sort_order: params.sortOrder || 'desc',
    mode,
  };

  const triggerRes = await api.post('/api/packets/datalogger/export', payload);
  const jobId = triggerRes.data?.job_id;
  if (!jobId) {
    throw new Error('Failed to start export job');
  }

  let downloadUrl = null;
  for (let attempt = 0; attempt < 90; attempt++) {
    await new Promise((resolve) => setTimeout(resolve, 1500));
    const statusRes = await api.get(`/api/jobs/EXPORT/${jobId}`);
    const job = statusRes.data;
    if (job.status === 'completed' && job.download_url) {
      downloadUrl = job.download_url;
      break;
    }
    if (job.status === 'failed') {
      throw new Error(job.error || 'CSV export job failed on worker');
    }
  }

  if (!downloadUrl) {
    throw new Error('CSV export timed out waiting for S3 file');
  }

  const link = document.createElement('a');
  link.href = downloadUrl;
  link.setAttribute('download', `ble_sense_export_${jobId.slice(0, 8)}.csv`);
  document.body.appendChild(link);
  link.click();
  link.remove();
  return true;
};

export default api;
