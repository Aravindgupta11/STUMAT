/**
 * API client for STUMAT.
 * Connects to the built-in full-stack Python backend (SQLite + Secure Storage).
 */
(function () {
  async function request(url, options = {}) {
    const opts = {
      credentials: 'same-origin',
      headers: { ...(options.headers || {}) },
      ...options,
    };
    if (opts.body && !(opts.body instanceof FormData) && typeof opts.body === 'object') {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(opts.body);
    }
    const res = await fetch(url, opts);
    let data = null;
    const ct = res.headers.get('content-type') || '';
    if (ct.includes('application/json')) {
      data = await res.json();
    } else {
      data = await res.text();
    }
    if (!res.ok) {
      const msg = (data && data.error) || (typeof data === 'string' && data) || `Request failed (${res.status})`;
      const err = new Error(msg);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function uploadWithProgress(url, method, formData, onProgress) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open(method, url, true);
      xhr.withCredentials = true;
      if (xhr.upload && typeof onProgress === 'function') {
        xhr.upload.addEventListener('progress', (e) => {
          if (e.lengthComputable) {
            onProgress(Math.round((e.loaded / e.total) * 100));
          }
        });
      }
      xhr.onload = () => {
        let data = null;
        try { data = JSON.parse(xhr.responseText); } catch (e) {}
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(data);
        } else {
          const err = new Error((data && data.error) || `Upload failed (${xhr.status})`);
          err.status = xhr.status;
          reject(err);
        }
      };
      xhr.onerror = () => reject(new Error('Network error during upload. Please try again.'));
      xhr.send(formData);
    });
  }

  function qs(params = {}) {
    const sp = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && String(v).trim() !== '') sp.set(k, v);
    });
    const str = sp.toString();
    return str ? `?${str}` : '';
  }

  window.API = {
    // Public
    getConfig: () => request('/api/config/public'),
    getStats: () => request('/api/stats'),
    getCatalog: () => request('/api/catalog'),
    getHome: () => request('/api/home'),
    getCommunity: () => request('/api/community'),

    // Auth & Profile
    me: () => request('/api/auth/me'),
    register: (body) => request('/api/auth/register', { method: 'POST', body }),
    verifyEmail: (token) => request('/api/auth/verify-email', { method: 'POST', body: { token } }),
    resendVerification: (email) => request('/api/auth/resend-verification', { method: 'POST', body: email ? { email } : {} }),
    login: (body) => request('/api/auth/login', { method: 'POST', body }),
    logout: () => request('/api/auth/logout', { method: 'POST' }),
    forgotPassword: (email) => request('/api/auth/forgot-password', { method: 'POST', body: { email } }),
    resetPassword: (body) => request('/api/auth/reset-password', { method: 'POST', body }),
    updateProfile: (body) => request('/api/profile', { method: 'PUT', body }),
    changePassword: (body) => request('/api/profile/password', { method: 'PUT', body }),
    getHistory: () => request('/api/profile/history'),

    // Dashboard
    getDashboard: () => request('/api/dashboard'),

    // Materials
    getMaterials: (params) => request(`/api/materials${qs(params)}`),
    getSuggestions: (q) => request(`/api/materials/suggestions${qs({ q })}`),
    getMaterial: (id) => request(`/api/materials/${encodeURIComponent(id)}`),
    getMyUploads: (status) => request(`/api/materials/mine${qs({ status })}`),
    uploadMaterial: (formData, onProgress) => uploadWithProgress('/api/materials', 'POST', formData, onProgress),
    updateMaterial: (id, bodyOrFormData, onProgress) => {
      if (bodyOrFormData instanceof FormData) {
        return uploadWithProgress(`/api/materials/${encodeURIComponent(id)}`, 'PUT', bodyOrFormData, onProgress);
      }
      return request(`/api/materials/${encodeURIComponent(id)}`, { method: 'PUT', body: bodyOrFormData });
    },
    deleteMaterial: (id) => request(`/api/materials/${encodeURIComponent(id)}`, { method: 'DELETE' }),

    // Interactions
    getBookmarks: () => request('/api/bookmarks'),
    toggleBookmark: (id) => request(`/api/bookmarks/${encodeURIComponent(id)}`, { method: 'POST' }),
    removeBookmark: (id) => request(`/api/bookmarks/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    rateMaterial: (id, score) => request(`/api/materials/${encodeURIComponent(id)}/rate`, { method: 'POST', body: { score } }),
    postComment: (id, content) => request(`/api/materials/${encodeURIComponent(id)}/comments`, { method: 'POST', body: { content } }),
    deleteComment: (id) => request(`/api/comments/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    toggleHelpful: (id) => request(`/api/comments/${encodeURIComponent(id)}/helpful`, { method: 'POST' }),
    reportMaterial: (id, body) => request(`/api/materials/${encodeURIComponent(id)}/report`, { method: 'POST', body }),

    // Notifications
    getNotifications: (filter = 'all') => request(`/api/notifications${qs({ filter })}`),
    markNotificationRead: (id) => request(`/api/notifications/${encodeURIComponent(id)}/read`, { method: 'POST' }),
    markAllNotificationsRead: () => request('/api/notifications/read-all', { method: 'POST' }),
    deleteNotification: (id) => request(`/api/notifications/${encodeURIComponent(id)}`, { method: 'DELETE' }),

    // Admin
    adminOverview: () => request('/api/admin/overview'),
    adminMaterials: (params) => request(`/api/admin/materials${qs(params)}`),
    adminReviewMaterial: (id, body) => request(`/api/admin/materials/${encodeURIComponent(id)}/review`, { method: 'POST', body }),
    adminUsers: (q = '') => request(`/api/admin/users${qs({ q })}`),
    adminManageUser: (id, action) => request(`/api/admin/users/${encodeURIComponent(id)}/manage`, { method: 'POST', body: { action } }),
    adminReports: () => request('/api/admin/reports'),
    adminResolveReport: (id, body) => request(`/api/admin/reports/${encodeURIComponent(id)}/resolve`, { method: 'POST', body }),
    adminAnnouncement: (body) => request('/api/admin/announcements', { method: 'POST', body }),
    adminAddCatalog: (entity, body) => request(`/api/admin/catalog/${entity}`, { method: 'POST', body }),
    adminDeleteCatalog: (entity, id) => request(`/api/admin/catalog/${entity}/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  };
})();
