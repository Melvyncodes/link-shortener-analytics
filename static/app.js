'use strict';

const form = document.querySelector('#create');
const notice = document.querySelector('#notice');
const list = document.querySelector('#links');
const analytics = document.querySelector('#analytics');
let selected;

function report(message) {
  notice.textContent = message;
  notice.hidden = false;
}

function element(tag, text, className) {
  const item = document.createElement(tag);
  item.textContent = text;
  if (className) item.className = className;
  return item;
}

async function request(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

async function loadLinks() {
  const links = await request('/api/links');
  list.replaceChildren(...links.map(link => {
    const path = '/r/' + link.slug;
    const row = element('li', '', 'link-row');
    const anchor = element('a', path);
    anchor.href = path;
    anchor.target = '_blank';
    anchor.rel = 'noopener noreferrer';
    const url = element('span', link.url, 'destination');
    url.title = link.url;
    const copy = element('button', 'Copy', 'secondary');
    copy.setAttribute('aria-label', 'Copy ' + link.slug);
    copy.onclick = async () => {
      try {
        await navigator.clipboard.writeText(new URL(path, location.origin).href);
        report('Copied ' + path);
      } catch {
        report('Clipboard unavailable. Copy the short link using its context menu.');
      }
    };
    const view = element('button', 'Analytics', 'secondary');
    view.setAttribute('aria-label', 'Analytics for ' + link.slug);
    view.onclick = () => showStats(link.slug).catch(error => report(error.message));
    row.append(anchor, url, element('span', link.total + ' visits'), copy, view);
    return row;
  }));
  if (!links.length) list.append(element('li', 'Create your first short link above.'));
}

async function showStats(slug) {
  selected = slug;
  const stats = await request('/api/stats/' + slug);
  if (selected !== slug) return;
  const peak = Math.max(1, ...stats.days.map(day => day.count));
  document.querySelector('#analytics-title').textContent = 'Analytics for /r/' + slug;
  document.querySelector('#summary').textContent = stats.total + ' total GET visits · last 30 days shown below';
  document.querySelector('#chart').replaceChildren(...stats.days.map(day => {
    const bar = element('div', '', 'bar');
    bar.style.height = (day.count / peak * 100) + '%';
    bar.title = day.day + ' · ' + day.count;
    return bar;
  }));
  document.querySelector('#axis').replaceChildren(element('span', stats.days[0].day), element('span', stats.days.at(-1).day));
  document.querySelector('#days').replaceChildren(...stats.days.toReversed().map(day => {
    const row = document.createElement('tr');
    row.append(element('td', day.day), element('td', day.count));
    return row;
  }));
  analytics.hidden = false;
}

form.addEventListener('submit', async event => {
  event.preventDefault();
  const button = form.querySelector('button');
  button.disabled = true;
  try {
    const payload = Object.fromEntries(new FormData(form));
    const link = await request('/api/links', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)
    });
    form.reset();
    report('Created ' + link.path);
    await loadLinks();
    await showStats(link.slug);
  } catch (error) {
    report(error.message || 'Could not create the link.');
  } finally {
    button.disabled = false;
  }
});

document.querySelector('#refresh').onclick = async () => {
  try {
    await Promise.all([showStats(selected), loadLinks()]);
  } catch (error) {
    report(error.message);
  }
};
loadLinks().catch(error => {
  list.replaceChildren(element('li', 'Could not load links.'));
  report(error.message);
});

const exportDays=document.createElement('button');
exportDays.type='button';
exportDays.className='secondary';
exportDays.textContent='Download daily visits';
document.querySelector('#days').closest('details').append(exportDays);
exportDays.onclick=()=>{
 const lines=Array.from(document.querySelector('#days').rows,row=>Array.from(row.cells,cell=>cell.textContent).join(','));
 const url=URL.createObjectURL(new Blob([['Date (UTC),Visits',...lines].join('\r\n')],{type:'text/csv'}));
 const link=document.createElement('a');
 link.href=url;
 link.download='daily-visits.csv';
 link.click();
 setTimeout(()=>URL.revokeObjectURL(url),1000);
};
