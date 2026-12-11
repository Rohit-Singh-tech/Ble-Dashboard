import { useState, useEffect } from 'react';
import api, { PRIMARY_URL } from './api';
import { useSensorData } from './hooks/useSensorData';

// Reusable Components
import SensorDetails from './components/SensorDetails';
import Notification from './components/Notification';
import Sidebar from './components/Sidebar';
import Header from './components/Header';
import BleSenseLogo from './components/BleSenseLogo';

// Authentication Pages
import Login from './pages/auth/Login';
import Register from './pages/auth/Register';
import ForgotPassword from './pages/auth/ForgotPassword';
import ResetPassword from './pages/auth/ResetPassword';

// Application Pages
import Overview from './pages/Overview';
import Analytics from './pages/Analytics';
import QueueMonitor from './pages/QueueMonitor';
import DataLoggerViewer from './pages/DataLoggerViewer';
import DataExport from './pages/DataExport';
import AdminPanel from './pages/AdminPanel';
import Settings from './pages/Settings';
import NotFound from './pages/NotFound';

import './App.css';

function App() {
  // Authentication & Session State
  const [token, setToken] = useState(localStorage.getItem('token') || '');
  const [user, setUser] = useState(null);
  const [authLoading, setAuthLoading] = useState(true);
  
  // Dashboard & Navigation State
  const [viewMode, setViewMode] = useState('overview'); // 'overview', 'graph', 'queue', 'datalogger', 'admin', 'settings'
  const [authView, setAuthView] = useState('login'); // 'login', 'register', 'forgot-password', 'reset-password'
  const [theme, setTheme] = useState(localStorage.getItem('theme') || 'dark');
  const [apiUrl] = useState(PRIMARY_URL);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(localStorage.getItem('sidebar_collapsed') === 'true');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const toggleSidebar = () => {
    const nextState = !sidebarCollapsed;
    setSidebarCollapsed(nextState);
    localStorage.setItem('sidebar_collapsed', String(nextState));
  };
  
  // Telemetry & Modal Selection State
  const [selectedSensor, setSelectedSensor] = useState(null);
  const [activeCategory, setActiveCategory] = useState('All');
  const [selectedAppId, setSelectedAppId] = useState('All');
  const [selectedDlPacket, setSelectedDlPacket] = useState(null);

  // Overview Tab Pagination & Filter State
  const [overviewPage, setOverviewPage] = useState(1);
  const [overviewLimit, setOverviewLimit] = useState(10);
  const [overviewSortField, setOverviewSortField] = useState('timestamp');
  const [overviewSortOrder, setOverviewSortOrder] = useState('desc');
  const [overviewSearch, setOverviewSearch] = useState('');
  const [overviewDeviceId, setOverviewDeviceId] = useState('All');
  const [overviewStartTime, setOverviewStartTime] = useState('');
  const [overviewEndTime, setOverviewEndTime] = useState('');

  // Inspector (DataLoggerViewer) Tab Pagination & Filter State
  const [inspectorPage, setInspectorPage] = useState(1);
  const [inspectorLimit, setInspectorLimit] = useState(8);
  const [inspectorSortOrder, setInspectorSortOrder] = useState('desc');
  const [inspectorSearch, setInspectorSearch] = useState('');
  const [inspectorDeviceId, setInspectorDeviceId] = useState('All');
  const [inspectorStartTime, setInspectorStartTime] = useState('');
  const [inspectorEndTime, setInspectorEndTime] = useState('');

  // Queue Monitor Tab Pagination & Filter State
  const [queuePage, setQueuePage] = useState(1);
  const [queueSortOrder, setQueueSortOrder] = useState('desc');
  const [queueSearch, setQueueSearch] = useState('');
  const [queueStatusFilter, setQueueStatusFilter] = useState('All');

  // Tag Registry State
  const [tagRegistry, setTagRegistry] = useState({});

  const {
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
    fetchRawPackets,
  } = useSensorData({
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
  });
  
  // Notification Toast Banner State
  const [notification, setNotification] = useState(null);

  // Password Reset Token State
  const [resetTokenVal, setResetTokenVal] = useState('');

  // Check URL query parameters for reset token or verify callback on initial mount
  useEffect(() => {
    const urlParams = new URLSearchParams(window.location.search);
    const tokenParam = urlParams.get('token');
    
    // Check if we are on a reset-password flow
    if (window.location.pathname.includes('reset-password') || tokenParam) {
      if (tokenParam) {
        setToken(''); // Ensure auth views trigger
        setResetTokenVal(tokenParam);
        window.location.hash = '#overview';
        setAuthView('reset-password');
      }
    }
  }, []);

  // Hash-based router listener for SPA state synchronization
  useEffect(() => {
    const handleHashChange = () => {
      const rawHash = window.location.hash || '#overview';
      const cleanHash = rawHash.split('?')[0].toLowerCase();
      
      if (cleanHash === '#overview') {
        setViewMode('overview');
      } else if (cleanHash === '#graph' || cleanHash === '#analytics') {
        setViewMode('graph');
      } else if (cleanHash === '#queue') {
        setViewMode('queue');
      } else if (cleanHash === '#datalogger' || cleanHash === '#inspector') {
        setViewMode('datalogger');
      } else if (cleanHash === '#export' || cleanHash === '#dataexport' || cleanHash === '#data-export' || cleanHash === '#export-data') {
        setViewMode('export');
      } else if (cleanHash === '#admin') {
        if (user && !user.is_superuser) {
          setViewMode('not-found');
        } else {
          setViewMode('admin');
        }
      } else if (cleanHash === '#settings') {
        setViewMode('settings');
      } else {
        setViewMode('not-found');
      }
    };

    handleHashChange();
    window.addEventListener('hashchange', handleHashChange);
    return () => window.removeEventListener('hashchange', handleHashChange);
  }, [user]);

  const navigateTo = (mode) => {
    let mappedHash = mode;
    if (mode === 'graph') mappedHash = 'analytics';
    if (mode === 'datalogger') mappedHash = 'inspector';
    if (mode === 'export') mappedHash = 'export';
    window.location.hash = '#' + mappedHash;
    setMobileMenuOpen(false);
  };

  // Set Theme Class on Body and HTML element
  useEffect(() => {
    localStorage.setItem('theme', theme);
    if (theme === 'light') {
      document.documentElement.classList.add('light-theme');
      document.body.classList.add('light-theme');
    } else {
      document.documentElement.classList.remove('light-theme');
      document.body.classList.remove('light-theme');
    }
  }, [theme]);



  // Helper for displaying notifications
  const showNotification = (type, message) => {
    setNotification({ type, message });
    setTimeout(() => setNotification(null), 5000);
  };

  // Fetch logged-in user profile
  const fetchUserProfile = async (authToken) => {
    try {
      setAuthLoading(true);
      const response = await api.get('/api/users/me');
      setUser(response.data);
    } catch (error) {
      console.error("Session verification failed:", error);
      handleLogout();
    } finally {
      setAuthLoading(false);
    }
  };

  // Verify token on mount or token change
  useEffect(() => {
    if (token) {
      fetchUserProfile(token);
    } else {
      setAuthLoading(false);
    }
  }, [token, apiUrl]);

  const fetchTagRegistry = async () => {
    if (!token) return;
    try {
      const response = await api.get('/api/registry');
      const tagMap = {};
      response.data.forEach(tag => {
        tagMap[tag.device_id] = {
          name: tag.name,
          breed: tag.breed || '',
          location: tag.location || '',
          weight: tag.weight || '',
          notes: tag.notes || ''
        };
      });
      setTagRegistry(tagMap);
    } catch (error) {
      console.error("Error fetching tag registry:", error);
    }
  };

  useEffect(() => {
    if (token) {
      fetchTagRegistry();
    }
  }, [token]);

  useEffect(() => {
    setSelectedSensor(null);
    setOverviewPage(1);
  }, [selectedAppId, activeCategory, overviewSearch, overviewLimit, overviewSortOrder, overviewDeviceId, overviewStartTime, overviewEndTime]);

  useEffect(() => {
    setSelectedDlPacket(null);
    setInspectorPage(1);
  }, [inspectorSearch, inspectorLimit, inspectorSortOrder, inspectorDeviceId, inspectorStartTime, inspectorEndTime]);

  useEffect(() => {
    setQueuePage(1);
  }, [queueSearch, queueStatusFilter, queueSortOrder]);

  const handleLogout = () => {
    localStorage.removeItem('token');
    setToken('');
    setUser(null);
    setViewMode('overview');
  };

  // RENDER SECURITY / AUTHENTICATION INTERFACES
  if (!token || authLoading) {
    return (
      <div className={`auth-container ${theme === 'light' ? 'light-theme' : ''}`}>
        <Notification notification={notification} />
        
        {authLoading ? (
          <div className="auth-card glassmorphism loading-auth">
            <div className="loader"></div>
            <h3>Verifying session...</h3>
          </div>
        ) : (
          <div className="auth-card glassmorphism">
            <div className="auth-logo">
              <BleSenseLogo size={68} className="auth-brand-logo" />
              <h2>BLE Sensor</h2>
            </div>
            
            {authView === 'login' && (
              <Login 
                apiUrl={apiUrl} 
                onLoginSuccess={(t) => {
                  localStorage.setItem('token', t);
                  setToken(t);
                }} 
                setAuthView={setAuthView} 
                showNotification={showNotification} 
              />
            )}

            {authView === 'register' && (
              <Register 
                apiUrl={apiUrl} 
                setAuthView={setAuthView} 
                showNotification={showNotification} 
              />
            )}

            {authView === 'forgot-password' && (
              <ForgotPassword 
                apiUrl={apiUrl} 
                setAuthView={setAuthView} 
                showNotification={showNotification} 
              />
            )}

            {authView === 'reset-password' && (
              <ResetPassword 
                apiUrl={apiUrl} 
                resetTokenVal={resetTokenVal}
                setResetTokenVal={setResetTokenVal} 
                setAuthView={setAuthView} 
                showNotification={showNotification} 
              />
            )}
            

          </div>
        )}
      </div>
    );
  }

  // RENDER AUTHENTICATED DASHBOARD
  const uniqueAppIds = ['All', ...new Set([...packets, ...statsPackets].map(p => p.appId).filter(id => id && id !== 'Unknown'))];

  return (
    <div className={`dashboard-wrapper ${sidebarCollapsed ? 'sidebar-collapsed' : ''} ${theme === 'light' ? 'light-theme' : ''}`}>
      <Notification notification={notification} />


        {/* Sidebar Nav */}
        <Sidebar 
          viewMode={viewMode} 
          setViewMode={navigateTo} 
          user={user} 
          onLogout={handleLogout} 
          isCollapsed={sidebarCollapsed}
          onToggle={toggleSidebar}
          mobileOpen={mobileMenuOpen}
          onCloseMobile={() => setMobileMenuOpen(false)}
        />

        {/* Main Content Area */}
        <main className="main-content">
          <Header 
            viewMode={viewMode}
            packets={packets}
            rawPackets={rawPackets}
            theme={theme}
            setTheme={setTheme}
            selectedAppId={selectedAppId}
            setSelectedAppId={setSelectedAppId}
            uniqueAppIds={uniqueAppIds}
            totalRecords={overviewTotal}
            queueTotal={queueTotal}
            inspectorTotal={inspectorTotal}
            onToggleMobile={() => setMobileMenuOpen(prev => !prev)}
          />

          {/* Conditional Page View Router */}
          {viewMode === 'overview' && (
            <Overview 
              theme={theme}
              packets={packets}
              statsPackets={statsPackets}
              loadingPackets={loadingPackets}
              activeCategory={activeCategory}
              setActiveCategory={setActiveCategory}
              selectedAppId={selectedAppId}
              setSelectedSensor={setSelectedSensor}
              currentPage={overviewPage}
              setCurrentPage={setOverviewPage}
              totalRecords={overviewTotal}
              hasMore={overviewHasMore}
              itemsPerPage={overviewLimit}
              setItemsPerPage={setOverviewLimit}
              sortField={overviewSortField}
              setSortField={setOverviewSortField}
              sortOrder={overviewSortOrder}
              setSortOrder={setOverviewSortOrder}
              deviceIdFilter={overviewSearch}
              setDeviceIdFilter={setOverviewSearch}
              selectedDeviceId={overviewDeviceId}
              setSelectedDeviceId={setOverviewDeviceId}
              startTime={overviewStartTime}
              setStartTime={setOverviewStartTime}
              endTime={overviewEndTime}
              setEndTime={setOverviewEndTime}
              deviceIdsList={deviceIdsList}
              tagRegistry={tagRegistry}
            />
          )}

          {viewMode === 'graph' && (
            <Analytics 
              packets={packets}
              loadingPackets={loadingPackets}
              selectedAppId={selectedAppId}
            />
          )}

          {viewMode === 'queue' && (
            <QueueMonitor 
              apiUrl={apiUrl}
              token={token}
              rawPackets={rawPackets}
              fetchRawPackets={fetchRawPackets}
              queueLoading={queueLoading}
              setQueueLoading={setQueueLoading}
              showNotification={showNotification}
              currentPage={queuePage}
              setCurrentPage={setQueuePage}
              totalRecords={queueTotal}
              hasMore={queueHasMore}
              itemsPerPage={10}
              queueSearch={queueSearch}
              setQueueSearch={setQueueSearch}
              queueStatusFilter={queueStatusFilter}
              setQueueStatusFilter={setQueueStatusFilter}
              queueSortOrder={queueSortOrder}
              setQueueSortOrder={setQueueSortOrder}
            />
          )}

          {viewMode === 'datalogger' && (
            <DataLoggerViewer 
              packets={packets}
              loadingPackets={loadingPackets}
              selectedDlPacket={selectedDlPacket}
              setSelectedDlPacket={setSelectedDlPacket}
              showNotification={showNotification}
              currentPage={inspectorPage}
              setCurrentPage={setInspectorPage}
              totalRecords={inspectorTotal}
              hasMore={inspectorHasMore}
              itemsPerPage={inspectorLimit}
              setItemsPerPage={setInspectorLimit}
              sortOrder={inspectorSortOrder}
              setSortOrder={setInspectorSortOrder}
              deviceIdFilter={inspectorSearch}
              setDeviceIdFilter={setInspectorSearch}
              selectedDeviceId={inspectorDeviceId}
              setSelectedDeviceId={setInspectorDeviceId}
              startTime={inspectorStartTime}
              setStartTime={setInspectorStartTime}
              endTime={inspectorEndTime}
              setEndTime={setInspectorEndTime}
              deviceIdsList={deviceIdsList}
              tagRegistry={tagRegistry}
            />
          )}

          {viewMode === 'export' && (
            <DataExport 
              deviceIdsList={deviceIdsList}
              tagRegistry={tagRegistry}
              showNotification={showNotification}
            />
          )}

          {viewMode === 'admin' && (
            <AdminPanel 
              apiUrl={apiUrl}
              token={token}
              user={user}
              showNotification={showNotification}
            />
          )}

          {viewMode === 'settings' && (
            <Settings 
              apiUrl={apiUrl}
              token={token}
              showNotification={showNotification}
            />
          )}

          {viewMode === 'not-found' && (
            <NotFound />
          )}
        </main>


      {/* Sensor Modal Overlay Details */}
      {selectedSensor && (
        <SensorDetails
          sensor={selectedSensor}
          onClose={() => setSelectedSensor(null)}
        />
      )}
    </div>
  );
}

export default App;