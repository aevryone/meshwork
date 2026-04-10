// WebSocket connection (with REST fallback)
let socket = null;
let wsConnected = false;
let currentChannel = '';

function initWebSocket() {
    if (typeof io === 'undefined') {
        console.log('socket.io not available, using REST polling');
        startPolling();
        return;
    }

    socket = io();

    socket.on('connect', () => {
        wsConnected = true;
        updateWsStatus(true);
        document.getElementById('live-badge').style.display = 'inline';
    });

    socket.on('disconnect', () => {
        wsConnected = false;
        updateWsStatus(false);
        document.getElementById('live-badge').style.display = 'none';
    });

    socket.on('agents_update', (agents) => {
        renderAgents(agents);
    });

    socket.on('channels_update', (channels) => {
        renderChannelSelect(channels);
    });

    socket.on('context_update', (ctx) => {
        renderContext(ctx);
    });

    socket.on('channel_messages', (data) => {
        if (data.channel === currentChannel) {
            renderMessages(data.messages);
        }
    });
}

function updateWsStatus(connected) {
    const el = document.getElementById('ws-status');
    el.className = 'ws-indicator ' + (connected ? 'connected' : 'disconnected');
    el.title = connected ? 'WebSocket connected' : 'WebSocket disconnected';
}

// --- Rendering ---

function renderAgents(agents) {
    const el = document.getElementById('agents-list');
    if (!agents.length) {
        el.innerHTML = '<div class="empty">No agents registered</div>';
        return;
    }
    el.innerHTML = agents.map(a => `
        <div class="agent-card">
            <div class="name">${a.name}</div>
            <div class="caps">${a.capabilities.join(', ') || 'no capabilities'}</div>
            <div class="status ${a.status}">${a.status}${a.provider ? ' | ' + a.provider : ''}${a.model ? ' | ' + a.model : ''}</div>
        </div>
    `).join('');
}

function renderChannelSelect(channels) {
    const el = document.getElementById('channel-select');
    if (!channels.length) {
        el.innerHTML = '<div class="empty">No channels</div>';
        return;
    }
    el.innerHTML = `<select onchange="selectChannel(this.value)">
        <option value="">Select channel...</option>
        ${channels.map(c => `<option value="${c}" ${c === currentChannel ? 'selected' : ''}>${c}</option>`).join('')}
    </select>`;
}

function renderMessages(messages) {
    const el = document.getElementById('messages-list');
    if (!messages.length) {
        el.innerHTML = '<div class="empty">No messages</div>';
        return;
    }
    el.innerHTML = messages.map(m => `
        <div class="msg-item">
            <span class="type">[${m.type}]</span>
            <span class="sender">${m.sender}</span>
            <span class="arrow">&rarr;</span>
            <span class="content-preview">${(m.content || '').substring(0, 80)}</span>
        </div>
    `).join('');
    el.scrollTop = el.scrollHeight;
}

function renderContext(ctx) {
    const el = document.getElementById('context-data');
    const keys = Object.keys(ctx);
    if (!keys.length) {
        el.innerHTML = '<div class="empty">No context data</div>';
        return;
    }
    el.innerHTML = keys.map(k => `
        <div style="margin-bottom: 8px">
            <div class="ctx-key">${k}</div>
            <div class="ctx-value">${JSON.stringify(ctx[k], null, 2)}</div>
        </div>
    `).join('');
}

// --- Actions ---

function selectChannel(channel) {
    currentChannel = channel;
    if (!channel) {
        document.getElementById('messages-list').innerHTML = '<div class="empty">Select a channel</div>';
        return;
    }
    if (wsConnected && socket) {
        socket.emit('subscribe_channel', { channel: channel });
    } else {
        loadMessagesREST(channel);
    }
}

// --- REST fallback ---

async function fetchJSON(url) {
    const res = await fetch(url);
    return res.json();
}

async function loadMessagesREST(channel) {
    try {
        const messages = await fetchJSON(`/api/messages/${channel}`);
        renderMessages(messages);
    } catch (e) {
        document.getElementById('messages-list').innerHTML = '<div class="empty">Failed to load</div>';
    }
}

async function refreshAll() {
    if (wsConnected && socket) {
        socket.emit('request_refresh');
        return;
    }
    // REST fallback
    try {
        const [agents, channels, ctx] = await Promise.all([
            fetchJSON('/api/agents'),
            fetchJSON('/api/channels'),
            fetchJSON('/api/context'),
        ]);
        renderAgents(agents);
        renderChannelSelect(channels);
        renderContext(ctx);
    } catch (e) {
        console.error('Refresh failed', e);
    }
}

function startPolling() {
    refreshAll();
    setInterval(refreshAll, 5000);
}

// Init
document.addEventListener('DOMContentLoaded', () => {
    initWebSocket();
    // Also do an initial REST load
    refreshAll();
});
