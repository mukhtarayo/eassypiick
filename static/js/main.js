document.addEventListener('DOMContentLoaded', () => {
  const tbodyMatches   = document.getElementById('tbodyMatches');
  const tbodyModeC     = document.getElementById('tbodyModeC');
  const tbodyPerMarket = document.getElementById('tbodyPerMarket');
  const alertBox       = document.getElementById('alertBox');

  function showError(msg){
    console.error(msg);
    if(alertBox){
      alertBox.textContent = msg;
      alertBox.classList.remove('d-none');
    } else { alert(msg); }
  }
  function clearError(){
    if(alertBox){ alertBox.classList.add('d-none'); alertBox.textContent = ''; }
  }

  const form = document.getElementById('fetchForm');
  const btnFetch = document.getElementById('btnFetch');
  if(!form){
    showError('Fetch form not found. Check templates/index.html');
    return;
  }

  form.addEventListener('submit', async (e)=>{
    e.preventDefault();
    clearError();
    if(btnFetch) btnFetch.disabled = true;
    tbodyMatches.innerHTML = '<tr><td colspan="11">Loading…</td></tr>';

    try{
      const data = new FormData(form);
      const qs = new URLSearchParams({
        date: data.get('date'),
        league: data.get('league'),
        season: data.get('season')
      });
      const resp = await fetch(`/api/matches?${qs}`, { method: 'GET' });
      if(!resp.ok){
        const text = await resp.text();
        showError(`Failed to fetch matches (${resp.status}). ${text.slice(0,200)}`);
        tbodyMatches.innerHTML = '<tr><td colspan="11">Error loading matches.</td></tr>';
        return;
      }
      let json;
      try { json = await resp.json(); }
      catch(err){
        const text = await resp.text();
        showError('Server did not return JSON. Check your API key and server logs.');
        console.error('Response text:', text);
        tbodyMatches.innerHTML = '<tr><td colspan="11">Unexpected response. See console.</td></tr>';
        return;
      }
      renderMatches(json.matches || []);
    }catch(err){
      showError('Network/JS error while fetching matches. See console.');
      console.error(err);
      tbodyMatches.innerHTML = '<tr><td colspan="11">Error loading matches.</td></tr>';
    }finally{
      if(btnFetch) btnFetch.disabled = false;
    }
  });

  function renderMatches(matches){
    if(!matches || matches.length===0){
      tbodyMatches.innerHTML = '<tr><td colspan="11">No matches found.</td></tr>';
      return;
    }
    tbodyMatches.innerHTML = '';
    for(const m of matches){
      const tr = document.createElement('tr');
      tr.dataset.fixtureId = m.fixture_id;
      tr.dataset.odds = JSON.stringify(m.odds || {});
      tr.innerHTML = `
        <td>${m.league||''}</td>
        <td>${new Date(m.utc).toLocaleString()}</td>
        <td><strong>${m.home}</strong></td>
        <td>${m.away}</td>
        <td class="mcol m-1X2">${fmt1x2(m.odds?.['1X2'])}</td>
        <td class="mcol m-BTTS">${fmtPairs(m.odds?.BTTS)}</td>
        <td class="mcol m-OU25">${fmtPairs(m.odds?.OU25)}</td>
        <td class="mcol m-DC">${fmtPairs(m.odds?.DC)}</td>
        <td class="mcol m-DNB">${fmtPairs(m.odds?.DNB)}</td>
        <td class="mcol m-CS">${fmtCS(m.odds?.CS)}</td>
        <td><button class="btn btn-sm btn-outline-success btn-row-analyze">Analyze</button></td>
      `;
      tbodyMatches.appendChild(tr);
    }
    tbodyMatches.querySelectorAll('.btn-row-analyze').forEach(btn=>{
      btn.addEventListener('click', async (e)=>{
        const tr = e.target.closest('tr');
        await analyzeOneRow(tr);
      });
    });
  }

  function fmt1x2(x){ if(!x) return '—'; return `H:${x.Home||'-'} / D:${x.Draw||'-'} / A:${x.Away||'-'}` }
  function fmtPairs(x){ if(!x) return '—'; return Object.entries(x).map(([k,v])=>`${k}:${v}`).join(' | '); }
  function fmtCS(list){ if(!list) return '—'; return list.map(v=>`${v.value}:${v.odd}`).join(' • '); }

  // Toggle columns by market
  for(const cb of document.querySelectorAll('.market-toggle')){
    cb.addEventListener('change', (e)=>{
      const val = e.target.value;
      for(const el of document.querySelectorAll(`.m-${val}`)){
        el.classList.toggle('d-none', !e.target.checked);
      }
    })
  }

  const btnAnalyze = document.getElementById('btnAnalyze');
  if(btnAnalyze){
    btnAnalyze.addEventListener('click', async ()=>{
      clearError();
      const rows = [...tbodyMatches.querySelectorAll('tr')];
      const payload = { matches: rows.map(rowToMatchPayload) };
      try{
        const resp = await fetch('/api/analyze', {
          method:'POST',
          headers:{'Content-Type':'application/json'},
          body: JSON.stringify(payload)
        });
        if(!resp.ok){
          const t = await resp.text();
          showError(`Analyze failed (${resp.status}). ${t.slice(0,200)}`);
          return;
        }
        const json = await resp.json();
        renderAll(json.results||[], false);
      }catch(err){
        showError('Network/JS error while analyzing. See console.');
        console.error(err);
      }
    });
  }

  function rowToMatchPayload(tr){
    const cells = tr.querySelectorAll('td');
    const odds = JSON.parse(tr.dataset.odds || '{}');
    return {
      league: cells[0]?.innerText, utc: cells[1]?.innerText,
      home: cells[2]?.innerText,   away: cells[3]?.innerText,
      fixture_id: tr.dataset.fixtureId, odds
    };
  }

  async function analyzeOneRow(tr){
    clearError();
    try{
      const payload = { matches: [ rowToMatchPayload(tr) ] };
      const resp = await fetch('/api/analyze', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify(payload)
      });
      if(!resp.ok){
        const t = await resp.text();
        showError(`Analyze failed (${resp.status}). ${t.slice(0,200)}`);
        return;
      }
      const json = await resp.json();
      renderAll(json.results || [], true);
    }catch(err){
      showError('Network/JS error while analyzing. See console.');
      console.error(err);
    }
  }

  function renderAll(rows, append=false){
    renderModeC(rows, append);
    renderPerMarket(rows, append);
  }

  function renderModeC(rows, append=false){
    if(!append) tbodyModeC.innerHTML = '';
    const filtered = (rows||[]).filter(r => r.status !== 'no-odds');
    if(filtered.length===0){
      if(!append || tbodyModeC.children.length===0){
        tbodyModeC.innerHTML = '<tr><td colspan="14">No analysis results (no 1X2 odds for these fixtures).</td></tr>';
      }
      return;
    }
    for(const r of filtered){
      const w = r.winner_mode || {}; const v = r.value_mode || {};
      const tags = (r.tags||[]).join(', ');
      const conf = (typeof r.factor_confidence==='number') ? r.factor_confidence.toFixed(1) : (r.factor_confidence||'-');
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td>${r.league||''}</td>
        <td>${r.utc||''}</td>
        <td>${r.market_pick||'-'}</td>
        <td><strong>${r.factor_pick||'-'}</strong></td>
        <td>${r.reason||'—'}</td>
        <td>${r.favoured||'—'}</td>
        <td>${conf}</td>
        <td>${r.flag_threshold ?? '-'}</td>
        <td>${r.edge_margin ?? '-'}</td>
        <td>H:${w.H ?? '-'} D:${w.D ?? '-'} A:${w.A ?? '-'}</td>
        <td>H:${v.H ?? '-'} D:${v.D ?? '-'} A:${v.A ?? '-'}</td>
        <td>Case ${r.case ?? '-'}</td>
        <td>${r.final_pick||'-'}</td>
        <td>${tags||'—'}</td>
      `;
      tbodyModeC.appendChild(tr);
    }
  }

  function renderPerMarket(rows, append=false){
    if(!tbodyPerMarket) return;
    if(!append) tbodyPerMarket.innerHTML = '';
    const filtered = (rows||[]).filter(r => r.status !== 'no-odds');
    if(filtered.length===0){
      if(!append || tbodyPerMarket.children.length===0){
        tbodyPerMarket.innerHTML = '<tr><td colspan="18">No per-market results.</td></tr>';
      }
      return;
    }
    for(const r of filtered){
      const tr = document.createElement('tr');
      const dcm = r.dc_market || {}; const dcf = r.dc_factor || {}; const dce = r.dc_edge || {};
      const dnbm = r.dnb_market || {}; const dnbf = r.dnb_factor || {}; const dnbe = r.dnb_edge || {};
      const csTop = (r.cs_top||[]).map(x=>`${x.score}:${x.prob}%`).join(' • ');
      tr.innerHTML = `
        <td>${r.league||''}</td>
        <td>${r.utc||''}</td>
        <td>${r.home||''} vs ${r.away||''}</td>
        <td>${fmtDC(dcm)}</td>
        <td>${fmtDC(dcf)}</td>
        <td>${fmtDC(dce,true)}</td>
        <td>${r.dc_pick||'-'}</td>
        <td>${fmtDNB(dnbm)}</td>
        <td>${fmtDNB(dnbf)}</td>
        <td>${fmtDNB(dnbe,true)}</td>
        <td>${r.dnb_pick||'-'}</td>
        <td>${r.btts_market_yes ?? '-'}</td>
        <td>${r.btts_factor_yes ?? '-'}</td>
        <td>${r.btts_edge ?? '-'}</td>
        <td>${r.ou25_market_over ?? '-'}</td>
        <td>${r.ou25_factor_over ?? '-'}</td>
        <td>${r.ou25_edge ?? '-'}</td>
        <td>${csTop || '—'}</td>
      `;
      tbodyPerMarket.appendChild(tr);
    }
  }

  function fmtDC(o, edge=false){
    if(!o || Object.keys(o).length===0) return '—';
    return `1X:${o['1X'] ?? '-'}${edge?'':'%'} | 12:${o['12'] ?? '-'}${edge?'':'%'} | X2:${o['X2'] ?? '-'}${edge?'':'%'}`;
  }
  function fmtDNB(o, edge=false){
    if(!o || Object.keys(o).length===0) return '—';
    return `H:${o['Home'] ?? '-'}${edge?'':'%'} | A:${o['Away'] ?? '-'}${edge?'':'%'}`;
  }
});
