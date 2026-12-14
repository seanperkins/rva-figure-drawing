// RVA Figure Drawing Calendar - App JS
// Event data is scraped from third-party pages: build DOM nodes with textContent
// and pass every data-driven link through safeHref().

let allEvents = [];
let filteredEvents = [];
let lastUpdated = null;
let currentMonth = new Date();
let map = null;
let markerLayer = null;
let venues = null;

// Color map for event sources
const sourceColors = {
    visarts: '#2563eb',    // Blue
    studio23: '#7c3aed',   // Purple
    artspace: '#059669',   // Green
    artworks: '#d97706',   // Amber
    vmfa: '#dc2626',       // Red
    eventbrite: '#6366f1'  // Indigo
};

const TAG_CLASSES = ['open-session', 'instructed', 'costumed', 'nude'];
const REGISTRATION_CLASSES = ['available', 'waitlist', 'closed', 'sold-out'];
const RICHMOND_CENTER = [37.5407, -77.4360];
const TILE_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
// Static markup: Leaflet renders the attribution as HTML
const TILE_ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors';

// Return the URL only when it is absolute http(s), otherwise null
function safeHref(url) {
    if (typeof url !== 'string') return null;
    try {
        const parsed = new URL(url);
        return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? parsed.href : null;
    } catch {
        return null;
    }
}

function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
}

// An outbound link, or plain text when the URL is missing or unsafe
function externalLink(url, text, className) {
    const href = safeHref(url);
    if (!href) return el('span', className, text);
    const link = el('a', className, text);
    link.href = href;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    return link;
}

function sourceColor(source) {
    return Object.hasOwn(sourceColors, source) ? sourceColors[source] : '#888';
}

function venueKey(address) {
    return String(address || '').replace(/\s+/g, ' ').trim();
}

// DOM Elements
const eventsList = document.getElementById('events-list');
const eventsCalendar = document.getElementById('events-calendar');
const eventsMap = document.getElementById('events-map');
const mapCanvas = document.getElementById('map-canvas');
const mapNote = document.getElementById('map-note');
const filterCost = document.getElementById('filter-cost');
const filterType = document.getElementById('filter-type');
const filterLocation = document.getElementById('filter-location');
const viewListBtn = document.getElementById('view-list');
const viewCalendarBtn = document.getElementById('view-calendar');
const viewMapBtn = document.getElementById('view-map');
const lastUpdatedEl = document.getElementById('last-updated');
const calMonthEl = document.getElementById('cal-month');
const calDaysEl = document.getElementById('cal-days');
const calPrevBtn = document.getElementById('cal-prev');
const calNextBtn = document.getElementById('cal-next');

// Initialize
async function init() {
    try {
        const response = await fetch('data/events.json');
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}: ${response.statusText}`);
        }
        const data = await response.json();

        allEvents = data.events || [];

        // Update last updated timestamp
        if (data.lastUpdated) {
            lastUpdated = data.lastUpdated;
            const date = new Date(data.lastUpdated);
            lastUpdatedEl.textContent = date.toLocaleDateString('en-US', {
                year: 'numeric',
                month: 'short',
                day: 'numeric',
                hour: 'numeric',
                minute: '2-digit'
            });
        }

        // Populate location filter
        populateLocationFilter();

        // Set up calendar subscription link
        setupSubscribeLink();

        // Apply filters and render
        applyFilters();

    } catch (error) {
        console.error('Failed to load events:', error);
        eventsList.replaceChildren(el('p', 'no-events', 'Failed to load events. Please try again later.'));
    }
}

function populateLocationFilter() {
    const locations = [...new Set(allEvents.map(e => e.location).filter(Boolean))].sort();
    locations.forEach(loc => {
        const option = document.createElement('option');
        option.value = loc;
        option.textContent = loc;
        filterLocation.appendChild(option);
    });
}

function setupSubscribeLink() {
    const subscribeBtn = document.getElementById('subscribe-btn');
    const copyBtn = document.getElementById('copy-url-btn');
    const hint = document.getElementById('subscribe-hint');

    // Build calendar URLs
    let basePath = window.location.pathname;
    if (basePath.endsWith('/')) {
        basePath = basePath.slice(0, -1);
    } else if (basePath.includes('.')) {
        basePath = basePath.replace(/\/[^/]*$/, '');
    }
    const calendarUrl = `${window.location.origin}${basePath}/data/calendar.ics`;
    const webcalUrl = calendarUrl.replace(/^https?:/, 'webcal:');

    // Subscribe button uses webcal:// protocol to open calendar app directly
    if (subscribeBtn) {
        subscribeBtn.href = webcalUrl;
    }

    // Copy URL button for users who prefer manual subscription
    if (copyBtn) {
        copyBtn.addEventListener('click', async () => {
            if (navigator.clipboard && navigator.clipboard.writeText) {
                try {
                    await navigator.clipboard.writeText(calendarUrl);
                    hint.textContent = 'URL copied! Paste into your calendar app\'s "Add by URL" option.';
                    hint.style.color = '#166534';
                    return;
                } catch (err) {
                    // Fall through to fallback
                }
            }
            // Fallback: show URL for manual copy
            hint.textContent = calendarUrl;
            hint.style.color = 'var(--text-muted)';
        });
    }
}

const RICHMOND_TZ = 'America/New_York';
const DEFAULT_DURATION_MS = 2 * 60 * 60 * 1000;

function addCalendarDays(dateStr, days) {
    const [y, m, d] = dateStr.split('-').map(Number);
    return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

function richmondParts(utcMs) {
    const fmt = new Intl.DateTimeFormat('en-US', {
        timeZone: RICHMOND_TZ,
        year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', second: '2-digit',
        hourCycle: 'h23'
    });
    const p = Object.fromEntries(fmt.formatToParts(new Date(utcMs)).map(x => [x.type, x.value]));
    return {
        stamp: `${p.year}${p.month}${p.day}T${p.hour}${p.minute}${p.second}`,
        asUtcMs: Date.UTC(
            Number(p.year), Number(p.month) - 1, Number(p.day),
            Number(p.hour), Number(p.minute), Number(p.second)
        )
    };
}

function richmondWallToUtcMs(dateStr, timeStr, fold = 0) {
    const [y, m, d] = dateStr.split('-').map(Number);
    const [hh, mm, ss = 0] = timeStr.split(':').map(Number);
    const wallUtc = Date.UTC(y, m - 1, d, hh, mm, ss);
    const edt = wallUtc + 4 * 3600 * 1000;
    const est = wallUtc + 5 * 3600 * 1000;
    const matches = [];
    if (richmondParts(edt).asUtcMs === wallUtc) matches.push(edt);
    if (richmondParts(est).asUtcMs === wallUtc) matches.push(est);
    if (matches.length === 2) return matches[fold ? 1 : 0];
    if (matches.length === 1) return matches[0];
    return fold ? edt : est;
}

function formatUtcStamp(utcMs) {
    return new Date(utcMs).toISOString().replace(/[-:]|\.\d{3}/g, '');
}

function resolveEffectiveWindow(event) {
    const startDate = event.date;
    let endDate = event.endDate || null;
    if (endDate && endDate < startDate) return null;
    if (!event.startTime) {
        const endDay = endDate || startDate;
        return {
            startUtc: richmondWallToUtcMs(startDate, '00:00:00'),
            endUtc: richmondWallToUtcMs(endDay, '23:59:59'),
            allDay: true,
            endDateExclusive: addCalendarDays(endDay, 1)
        };
    }
    const startUtc = richmondWallToUtcMs(startDate, event.startTime);
    let endUtc;
    if (event.endTime) {
        if (event.endTime <= event.startTime) {
            if (endDate === startDate) return null;
            endDate = endDate || addCalendarDays(startDate, 1);
        }
        const targetDay = endDate || startDate;
        endUtc = richmondWallToUtcMs(targetDay, event.endTime);
        if (endUtc <= startUtc) {
            endUtc = richmondWallToUtcMs(targetDay, event.endTime, 1);
        }
    } else if (endDate && endDate > startDate) {
        endUtc = richmondWallToUtcMs(endDate, '23:59:59');
    } else {
        endUtc = startUtc + DEFAULT_DURATION_MS;
    }
    if (endUtc <= startUtc) return null;
    return { startUtc, endUtc, allDay: false, endDateExclusive: null };
}

function isEventActive(event, nowMs = Date.now()) {
    if (!event || !event.date) return false;
    const win = resolveEffectiveWindow(event);
    return win !== null && win.endUtc >= nowMs;
}

function applyFilters() {
    const costFilter = filterCost.value;
    const typeFilter = filterType.value;
    const locationFilter = filterLocation.value;
    const nowMs = Date.now();

    filteredEvents = allEvents.filter(event => {
        // Only show events whose effective Richmond end time has not passed
        if (!isEventActive(event, nowMs)) return false;

        // Cost filter - simplified logic with defensive checks
        const costText = event.cost ? event.cost.toLowerCase() : '';
        const isFreeEvent = event.costValue === 0 ||
                           event.costValue === null ||
                           costText.includes('free');

        if (costFilter === 'free' && !isFreeEvent) return false;
        if (costFilter === 'paid' && isFreeEvent) return false;

        // Type filter
        if (typeFilter !== 'all' && !(event.tags || []).includes(typeFilter)) {
            return false;
        }

        // Location filter
        if (locationFilter !== 'all' && event.location !== locationFilter) {
            return false;
        }

        return true;
    });

    // Sort by date
    filteredEvents.sort((a, b) => {
        if (a.date !== b.date) return a.date.localeCompare(b.date);
        return (a.startTime || '').localeCompare(b.startTime || '');
    });

    renderList();
    renderCalendar();
    renderMap();
}

function shortDate(date) {
    return new Date(date + 'T12:00:00').toLocaleDateString('en-US', {
        weekday: 'short',
        month: 'short',
        day: 'numeric'
    });
}

function renderList() {
    if (filteredEvents.length === 0) {
        eventsList.replaceChildren(el('p', 'no-events', 'No upcoming events match your filters.'));
        return;
    }

    eventsList.replaceChildren(...filteredEvents.map(eventCard));
}

function eventCard(event) {
    const card = el('article', 'event-card');
    card.style.borderLeftColor = sourceColor(event.source);

    const header = el('div', 'event-header');
    header.append(el('div', 'event-date', shortDate(event.date)), calendarMenu(event));

    const title = el('h2', 'event-title');
    title.append(externalLink(event.url, event.title));

    const meta = el('div', 'event-meta');
    const timeStr = formatTimeRange(event.startTime, event.endTime);
    if (timeStr) meta.append(el('span', 'event-time', timeStr));
    const location = el('span', 'event-location');
    if (event.address) {
        const mapsUrl = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(event.address)}`;
        location.append(externalLink(mapsUrl, event.location || event.address));
    } else {
        location.textContent = event.location || '';
    }
    meta.append(location, el('span', 'event-cost', event.cost));

    const tags = el('div', 'event-tags');
    (event.tags || []).forEach(tag => {
        const className = TAG_CLASSES.includes(tag) ? `tag ${tag}` : 'tag';
        tags.append(el('span', className, String(tag).replace('-', ' ')));
    });
    const status = event.registrationStatus;
    if (REGISTRATION_CLASSES.includes(status)) {
        tags.append(el('span', `registration-status ${status}`, status));
    }

    card.append(header, title, meta, tags);
    return card;
}

function calendarMenu(event) {
    const wrapper = el('div', 'add-to-cal-wrapper');
    const menu = el('div', 'calendar-menu');
    menu.setAttribute('role', 'menu');

    const toggle = el('button', 'add-to-cal');
    toggle.setAttribute('aria-label', 'Add to calendar options');
    const icon = el('span', null, '📅');
    icon.setAttribute('aria-hidden', 'true');
    toggle.append(icon, el('span', 'add-to-cal-text', 'Add to Calendar'));
    toggle.addEventListener('click', () => toggleCalendarMenu(menu));

    const google = externalLink(getGoogleCalendarUrl(event), 'Google Calendar');
    google.setAttribute('role', 'menuitem');
    const download = el('button', null, 'Download ICS');
    download.setAttribute('role', 'menuitem');
    download.addEventListener('click', () => downloadEventICS(event));

    menu.append(google, download);
    wrapper.append(toggle, menu);
    return wrapper;
}

function formatTimeRange(start, end) {
    if (!start) return '';

    const formatTime = (t) => {
        const [h, m] = t.split(':').map(Number);
        const ampm = h >= 12 ? 'pm' : 'am';
        const hour = h % 12 || 12;
        return m === 0 ? `${hour}${ampm}` : `${hour}:${m.toString().padStart(2, '0')}${ampm}`;
    };

    if (!end) return formatTime(start);
    return `${formatTime(start)} - ${formatTime(end)}`;
}

// ICS line folding per RFC 5545 (max 75 UTF-8 octets per line without splitting code points)
function foldICSLine(line) {
    const encoder = new TextEncoder();
    const maxOctets = 75;
    if (encoder.encode(line).length <= maxOctets) return line;

    const out = [];
    let current = '';
    let octets = 0;
    for (const ch of line) {
        const len = encoder.encode(ch).length;
        if (octets + len > maxOctets && current) {
            out.push(current);
            current = ' ' + ch;
            octets = 1 + len;
        } else {
            current += ch;
            octets += len;
        }
    }
    if (current) out.push(current);
    return out.join('\r\n');
}

function eventPlace(event) {
    return [event.location, event.address].filter(Boolean).join(', ');
}

function eventDetails(event) {
    const url = safeHref(event.url);
    return [
        event.description,
        event.cost ? `Cost: ${event.cost}` : '',
        url ? `Register: ${url}` : ''
    ].filter(Boolean).join('\n\n');
}

function generateICS(event) {
    const escapeICS = (str) => {
        if (!str) return '';
        return str
            .replace(/\r\n?/g, '\n')
            .replace(/\\/g, '\\\\')
            .replace(/;/g, '\\;')
            .replace(/,/g, '\\,')
            .replace(/\n/g, '\\n');
    };

    const uid = `${event.date}-${(event.startTime || '0000').replace(':', '')}-${event.source}@rvafiguredrawing`;
    const win = resolveEffectiveWindow(event);
    if (!win) return '';
    const stampMs = Date.parse(lastUpdated) || win.startUtc;
    const url = safeHref(event.url);
    const cancelled = event.status === 'cancelled';
    const summaryTitle = cancelled && !String(event.title || '').toUpperCase().startsWith('[CANCELLED]')
        ? `[CANCELLED] ${event.title || ''}`
        : (event.title || '');
    const startLine = win.allDay
        ? `DTSTART;VALUE=DATE:${event.date.replace(/-/g, '')}`
        : `DTSTART:${formatUtcStamp(win.startUtc)}`;
    const endLine = win.allDay
        ? `DTEND;VALUE=DATE:${win.endDateExclusive.replace(/-/g, '')}`
        : `DTEND:${formatUtcStamp(win.endUtc)}`;

    const lines = [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//RVA Figure Drawing//Calendar//EN',
        'CALSCALE:GREGORIAN',
        'METHOD:PUBLISH',
        'BEGIN:VEVENT',
        foldICSLine(`UID:${uid}`),
        `DTSTAMP:${formatUtcStamp(stampMs)}`,
        startLine,
        endLine,
        cancelled ? 'STATUS:CANCELLED' : '',
        foldICSLine(`SUMMARY:${escapeICS(summaryTitle)}`),
        foldICSLine(`LOCATION:${escapeICS(eventPlace(event))}`),
        foldICSLine(`DESCRIPTION:${escapeICS(eventDetails(event))}`),
        url ? foldICSLine(`URL:${url}`) : '',
        'END:VEVENT',
        'END:VCALENDAR'
    ].filter(Boolean);

    return lines.join('\r\n');
}

function getGoogleCalendarUrl(event) {
    const win = resolveEffectiveWindow(event);
    if (!win) return '';
    const cancelled = event.status === 'cancelled';
    const summaryTitle = cancelled && !String(event.title || '').toUpperCase().startsWith('[CANCELLED]')
        ? `[CANCELLED] ${event.title || ''}`
        : (event.title || '');
    const dates = win.allDay
        ? `${event.date.replace(/-/g, '')}/${win.endDateExclusive.replace(/-/g, '')}`
        : `${formatUtcStamp(win.startUtc)}/${formatUtcStamp(win.endUtc)}`;

    const params = new URLSearchParams({
        action: 'TEMPLATE',
        text: summaryTitle,
        dates,
        ctz: RICHMOND_TZ,
        location: eventPlace(event),
        details: eventDetails(event)
    });

    return `https://calendar.google.com/calendar/render?${params.toString()}`;
}

function closeCalendarMenus() {
    document.querySelectorAll('.calendar-menu.open').forEach(m => m.classList.remove('open'));
}

function toggleCalendarMenu(menu) {
    const isOpen = menu.classList.contains('open');

    closeCalendarMenus();

    if (!isOpen) {
        menu.classList.add('open');
    }
}

// Close menus when clicking outside
document.addEventListener('click', (e) => {
    if (!e.target.closest('.add-to-cal-wrapper')) {
        closeCalendarMenus();
    }
});

function downloadEventICS(event) {
    closeCalendarMenus();

    const icsContent = generateICS(event);
    const blob = new Blob([icsContent], { type: 'text/calendar;charset=utf-8' });
    const url = URL.createObjectURL(blob);

    const safeTitle = event.title.toLowerCase().replace(/[^a-z0-9]+/g, '-').substring(0, 50);
    const filename = `${event.date}-${safeTitle}.ics`;

    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
}

function calendarCell(className, day) {
    const cell = el('div', className);
    cell.append(el('span', 'cal-day-num', day));
    return cell;
}

function renderCalendar() {
    const year = currentMonth.getFullYear();
    const month = currentMonth.getMonth();

    calMonthEl.textContent = currentMonth.toLocaleDateString('en-US', {
        month: 'long',
        year: 'numeric'
    });

    const firstDay = new Date(year, month, 1);
    const lastDay = new Date(year, month + 1, 0);
    const startPad = firstDay.getDay();
    const totalDays = lastDay.getDate();

    const today = new Date();
    const todayStr = today.toISOString().split('T')[0];

    // Get events for this month
    const monthEvents = {};
    filteredEvents.forEach(event => {
        const eventDate = new Date(event.date + 'T12:00:00');
        if (eventDate.getFullYear() === year && eventDate.getMonth() === month) {
            if (!monthEvents[event.date]) monthEvents[event.date] = [];
            monthEvents[event.date].push(event);
        }
    });

    const cells = [];

    // Previous month padding
    const prevMonth = new Date(year, month, 0);
    for (let i = startPad - 1; i >= 0; i--) {
        cells.push(calendarCell('cal-day other-month', prevMonth.getDate() - i));
    }

    // Current month days
    for (let day = 1; day <= totalDays; day++) {
        const dateStr = `${year}-${String(month + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
        const cell = calendarCell(dateStr === todayStr ? 'cal-day today' : 'cal-day', day);
        const dayEvents = monthEvents[dateStr] || [];

        dayEvents.slice(0, 2).forEach(e => {
            const label = String(e.location || e.title).split(' ')[0];
            const entry = externalLink(e.url, label, 'cal-event');
            entry.title = e.title;
            entry.style.background = sourceColor(e.source);
            cell.append(entry);
        });

        if (dayEvents.length > 2) {
            const more = el('div', 'cal-event', `+${dayEvents.length - 2} more`);
            more.style.background = '#666';
            cell.append(more);
        }
        cells.push(cell);
    }

    // Next month padding
    const endPad = (7 - ((startPad + totalDays) % 7)) % 7;
    for (let day = 1; day <= endPad; day++) {
        cells.push(calendarCell('cal-day other-month', day));
    }

    calDaysEl.replaceChildren(...cells);
}

function venuePopup(name, events) {
    const popup = el('div', 'map-popup');
    popup.append(el('strong', null, name));
    const list = el('ul');
    events.slice(0, 5).forEach(event => {
        const item = el('li');
        item.append(el('span', 'map-popup-date', shortDate(event.date)), externalLink(event.url, event.title));
        list.append(item);
    });
    popup.append(list);
    if (events.length > 5) popup.append(el('p', null, `+${events.length - 5} more`));
    return popup;
}

// Redraw markers for the filtered events; a hidden map is drawn when it opens
function renderMap() {
    if (!map || !venues || eventsMap.classList.contains('hidden')) return;
    markerLayer.clearLayers();

    const byVenue = new Map();
    let unmapped = 0;
    filteredEvents.forEach(event => {
        const key = venueKey(event.address);
        const venue = Object.hasOwn(venues, key) ? venues[key] : null;
        if (!venue || !Number.isFinite(venue.lat) || !Number.isFinite(venue.lng)) {
            unmapped += 1;
            return;
        }
        if (!byVenue.has(key)) byVenue.set(key, { venue, events: [] });
        byVenue.get(key).events.push(event);
    });

    const points = [];
    byVenue.forEach(({ venue, events }) => {
        const name = events[0].location || venue.location || venue.address;
        const point = [venue.lat, venue.lng];
        points.push(point);
        L.marker(point, { title: name, alt: name })
            .bindPopup(venuePopup(name, events))
            .addTo(markerLayer);
    });

    if (points.length) map.fitBounds(points, { padding: [40, 40], maxZoom: 14 });
    if (!filteredEvents.length) {
        mapNote.textContent = 'No upcoming events match your filters.';
    } else {
        mapNote.textContent = unmapped
            ? `${unmapped} of ${filteredEvents.length} sessions have no map location; see the List view.`
            : '';
    }
}

async function openMap() {
    if (typeof L === 'undefined') {
        mapNote.textContent = 'The map could not load. Use the List view instead.';
        return;
    }
    if (!map) {
        map = L.map(mapCanvas).setView(RICHMOND_CENTER, 12);
        L.tileLayer(TILE_URL, { maxZoom: 19, attribution: TILE_ATTRIBUTION }).addTo(map);
        markerLayer = L.layerGroup().addTo(map);
    }
    map.invalidateSize();
    if (!venues) {
        try {
            const response = await fetch('data/venues.json');
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            venues = await response.json();
        } catch (error) {
            console.error('Failed to load venues:', error);
            mapNote.textContent = 'Venue locations could not load. Try again later.';
            return;
        }
    }
    renderMap();
}

const views = [
    { button: viewListBtn, panel: eventsList },
    { button: viewCalendarBtn, panel: eventsCalendar },
    { button: viewMapBtn, panel: eventsMap }
];

function showView(button) {
    views.forEach(view => {
        const active = view.button === button;
        view.button.classList.toggle('active', active);
        view.button.setAttribute('aria-selected', String(active));
        view.panel.classList.toggle('hidden', !active);
    });
}

// Event Listeners
filterCost.addEventListener('change', applyFilters);
filterType.addEventListener('change', applyFilters);
filterLocation.addEventListener('change', applyFilters);

viewListBtn.addEventListener('click', () => showView(viewListBtn));
viewCalendarBtn.addEventListener('click', () => showView(viewCalendarBtn));
viewMapBtn.addEventListener('click', () => {
    showView(viewMapBtn);
    openMap();
});

calPrevBtn.addEventListener('click', () => {
    currentMonth.setMonth(currentMonth.getMonth() - 1);
    renderCalendar();
});

calNextBtn.addEventListener('click', () => {
    currentMonth.setMonth(currentMonth.getMonth() + 1);
    renderCalendar();
});

// Start
init();
