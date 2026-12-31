// The player search box with suggestions (player comparison and batter vs pitcher)
import { getPlayerById, searchPlayers, searchKey, displayName } from './data.js';

const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

function findPlayers(query) {
    if (/^\d+$/.test(query)) {
        const player = getPlayerById(Number(query));
        return player ? [player] : [];
    }
    if (query.length < 2) return [];
    const q = searchKey(query);
    const score = p => {
        const name = searchKey(displayName(p.ID));
        return name === q ? 0 : name.startsWith(q) ? 1 : name.includes(q) ? 2 : 3;  // 3: a former name
    };
    return searchPlayers(query).sort((a, b) => score(a) - score(b)).slice(0, 8);
}

// Stands in for the logo of a team that has none
export const teamAbbrMark = abbr => `<span class="card-abbr">${esc(abbr)}</span>`;

// The logo of a player card, sized as on the Hall of Fame page. With no logo, or while the team is still loading, the
// space is kept so names line up across cards.
export function cardLogo(img) {
    return `<div class="hof-player-logo-container">${img || ''}</div>`;
}

// Returns the element to place; onPick gets the chosen player's ID
export function playerSearch(onPick, label = 'Search for a player') {
    const wrap = document.createElement('div');
    wrap.className = 'compare-search';
    wrap.innerHTML = `
        <input type="text" placeholder="Search name or ID" aria-label="${esc(label)}" autocomplete="off">
        <div class="compare-suggestions" role="listbox"></div>`;

    const input = wrap.querySelector('input');
    const list = wrap.querySelector('.compare-suggestions');
    let matches = [];
    let active = -1;  // nothing is highlighted until the arrow keys are used; Enter then takes the first match

    const show = () => {
        matches = findPlayers(input.value.trim());
        active = -1;
        const names = matches.map(p => displayName(p.ID));
        list.innerHTML = matches.map((p, i) => {
            const label = names.indexOf(names[i]) !== names.lastIndexOf(names[i]) ? `${names[i]} (#${p.ID})` : names[i];
            return `<div class="suggestion-item" role="option" data-i="${i}">${esc(label)}</div>`;
        }).join('');
        list.style.display = matches.length ? 'block' : 'none';
    };
    const pick = i => {
        if (!matches[i]) return;
        input.value = '';
        onPick(matches[i].ID);
    };

    input.addEventListener('input', show);
    input.addEventListener('focus', show);
    input.addEventListener('blur', () => { list.style.display = 'none'; });
    input.addEventListener('keydown', e => {
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            e.preventDefault();
            if (!matches.length) return;
            const down = e.key === 'ArrowDown';
            active = active < 0 ? (down ? 0 : matches.length - 1)
                : (active + (down ? 1 : matches.length - 1)) % matches.length;
            [...list.children].forEach((item, i) => item.classList.toggle('active', i === active));
            list.children[active].scrollIntoView({ block: 'nearest' });
        } else if (e.key === 'Enter') {
            pick(Math.max(active, 0));
        } else if (e.key === 'Escape') {
            list.style.display = 'none';
        }
    });
    // mousedown, so the pick happens before the input's blur hides the list
    list.addEventListener('mousedown', e => {
        e.preventDefault();
        const item = e.target.closest('.suggestion-item');
        if (item) pick(Number(item.dataset.i));
    });
    return wrap;
}
