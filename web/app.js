'use strict';

// ---------------------------------------------------------------- Stato
let S;                    // risposta di /api/cv: dati, schema, revisione...
let modifiche = 0;        // cresce a ogni modifica: dice se l'anteprima e' vecchia
let salvate = 0;
let timer, salvataggio = Promise.resolve();
const traduzioni = new Set();
const LINGUE = { it: 'Italiano', en: 'Inglese' };

const $ = id => document.getElementById(id);
const uguali = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const copia = x => structuredClone(x);
const nuovoId = base => `${base}-${crypto.randomUUID().slice(0, 8)}`;

/** Crea un elemento: h('p', { class: 'aiuto' }, 'testo', altroElemento) */
function h(tag, attributi = {}, ...figli) {
  const el = document.createElement(tag);
  for (const [nome, valore] of Object.entries(attributi || {})) {
    if (valore == null) continue;
    if (nome.startsWith('on')) el.addEventListener(nome.slice(2), valore);
    else if (nome in el && typeof valore !== 'string') el[nome] = valore;
    else if (valore !== false) el.setAttribute(nome, valore);
  }
  if ('value' in attributi) el.value = attributi.value ?? '';
  el.append(...figli.flat(3).filter(f => f != null && f !== false && f !== ''));
  return el;
}
const bottone = (testo, azione, classe = '', altro = {}) =>
  h('button', { type: 'button', class: classe, onclick: azione, ...altro }, testo);

async function chiama(indirizzo, corpo, tipo = 'application/json') {
  let risposta;
  try {
    risposta = await fetch(indirizzo, corpo === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': tipo },
      body: tipo === 'application/json' ? JSON.stringify(corpo) : corpo,
    });
  } catch {
    throw new Error('Il programma non risponde. Riavvialo dal terminale con: make');
  }
  const dati = await risposta.json();
  if (!risposta.ok) throw Object.assign(new Error(dati.errore), { stato: risposta.status });
  return dati;
}

// ---------------------------------------------------------------- Salvataggio automatico
function cambiato() {
  modifiche++;
  $('salvataggio').textContent = 'Salvataggio…';
  document.dispatchEvent(new Event('cambiato'));
  clearTimeout(timer);
  timer = setTimeout(() => salva().catch(() => {}), 600);
}

function salva() {
  clearTimeout(timer);
  salvataggio = salvataggio.catch(() => {}).then(async () => {
    if (salvate === modifiche) return;
    const versione = modifiche;
    try {
      S.revisione = (await chiama('/api/salva', { cv: S.cv, revisione: S.revisione })).revisione;
      salvate = versione;
      avvisa('salvataggio');
      if (salvate === modifiche) $('salvataggio').textContent = 'Salvato';
    } catch (errore) {
      $('salvataggio').textContent = 'Non salvato';
      avvisa('salvataggio', errore.message, errore.stato === 409 &&
        bottone('Ricarica la pagina', () => { salvate = modifiche; location.reload(); }));
      throw errore;
    }
  });
  return salvataggio;
}
addEventListener('beforeunload', e => { if (salvate !== modifiche || templateInSospeso) e.preventDefault(); });

function avvisa(chiave, testo, azione) {
  document.querySelector(`[data-avviso="${chiave}"]`)?.remove();
  if (testo) $('avvisi').append(h('div', { class: 'avviso grave', role: 'alert', 'data-avviso': chiave }, testo, azione));
}

// ---------------------------------------------------------------- Traduzione
// "da" e' l'italiano da cui viene l'inglese; "rivista" vuol dire confermato o scritto a mano.
function statoInglese(t) {
  if (!t.it?.trim()) return '';
  if (!t.en) return 'manca';
  if (t.rivista) return t.da === t.it ? 'rivista' : 'da ricontrollare';
  return t.da === t.it ? 'automatica' : 'da aggiornare';
}
const daTradurre = t => ['manca', 'da aggiornare'].includes(statoInglese(t));

async function traduci(testi) {
  testi = testi.filter(daTradurre);
  if (!testi.length || S.problema_traduttore) return;
  const originali = testi.map(t => t.it);
  const lavoro = chiama('/api/traduci', { testi: originali }).then(({ traduzioni }) => {
    testi.forEach((t, i) => {
      // Nel frattempo il testo puo' essere cambiato, o l'inglese scritto a mano.
      if (t.it === originali[i] && daTradurre(t)) Object.assign(t, { en: traduzioni[i], da: t.it, rivista: false });
    });
    avvisa('traduzione');
    cambiato();
  }).catch(errore => avvisa('traduzione', errore.message)).finally(() => traduzioni.delete(lavoro));
  traduzioni.add(lavoro);
  return lavoro;
}

/** I testi da tradurre di tutto il CV: servono prima di generare l'inglese. */
function tuttiITesti() {
  const trovati = [];
  const campi = (contenitore, elenco) => {
    for (const [campo, , genere] of elenco) {
      if (genere === 'tradotto' && contenitore[campo]) trovati.push(contenitore[campo]);
      if (genere === 'punti') for (const p of contenitore.punti || []) if (p.testo) trovati.push(p.testo);
    }
  };
  campi(S.cv.dati, S.schema.dati);
  for (const [sezione, voci] of Object.entries(S.cv.archivio))
    for (const voce of voci) campi(voce, S.schema.campi[S.schema.sezioni[sezione].tipo]);
  for (const scelte of [...S.cv.ambiti, ...S.cv.candidature.map(c => c.modifiche || {})])
    for (const campo of ['ruolo', 'profilo']) if (scelte[campo]) trovati.push(scelte[campo]);
  return trovati;
}

// ---------------------------------------------------------------- Campi
function campoSemplice(etichetta, valore, alCambio, altro = {}) {
  const input = h(altro.righe ? 'textarea' : 'input', { value: valore, rows: altro.righe, placeholder: altro.esempio });
  input.addEventListener('input', () => { alCambio(input.value); cambiato(); });
  return h('label', { class: 'campo' + (altro.largo ? ' largo' : '') }, etichetta, input);
}

/** Campo in italiano con l'inglese sotto. `t` viene modificato, poi si chiama alCambio(t). */
function campoTradotto(etichetta, t, alCambio, { righe, largo, nome } = {}) {
  const tag = righe ? 'textarea' : 'input';
  const italiano = h(tag, { value: t.it, rows: righe });
  const inglese = h(tag, { value: t.en, rows: righe, lang: 'en', 'aria-label': `${etichetta}, inglese` });
  const riassunto = h('summary');
  const conferma = bottone('Va bene così', () => { Object.assign(t, { rivista: true, da: t.it }); fatto(); italiano.focus(); });
  const rifai = bottone('Traduci di nuovo', async () => {
    Object.assign(t, { rivista: false, en: '' });
    await traduci([t]);
    fatto();
  }, 'lieve');
  const pannello = h('details', { class: 'inglese' }, riassunto, inglese, !nome && h('div', { class: 'azioni' }, conferma, rifai));

  function mostra() {
    const stato = statoInglese(t);
    if (document.activeElement !== inglese) inglese.value = t.en ?? '';
    pannello.hidden = !t.it?.trim();
    // Il resto dell'inglese si vede con l'interruttore "Mostra l'inglese".
    pannello.classList.toggle('da-leggere', !nome && !!stato && stato !== 'rivista' && !(daTradurre(t) && !S.problema_traduttore));
    conferma.hidden = !t.en || stato === 'rivista';
    rifai.hidden = !!S.problema_traduttore;
    if (nome) riassunto.replaceChildren(t.en ? `In inglese: ${t.en}` : 'In inglese è uguale');
    else riassunto.replaceChildren(`Inglese: ${t.en || ''} `, stato !== 'rivista' && stato ? h('mark', {}, stato) : '');
  }
  function fatto() { alCambio(t); cambiato(); mostra(); }

  italiano.addEventListener('input', () => { t.it = italiano.value; if (!t.it.trim() && !t.rivista) t.en = ''; fatto(); });
  if (!nome) italiano.addEventListener('change', async () => { await traduci([t]); alCambio(t); mostra(); });
  inglese.addEventListener('input', () => {
    t.en = inglese.value;
    if (!nome) Object.assign(t, { rivista: !!t.en.trim(), da: t.it });
    fatto();
  });
  mostra();
  return h('div', { class: 'campo' + (largo ? ' largo' : '') }, h('label', { class: 'campo' }, etichetta, italiano), pannello);
}

function casella(etichetta, attiva, alCambio, altro = {}) {
  return h('label', { class: 'scelta' }, h('input', {
    type: altro.gruppo ? 'radio' : 'checkbox', name: altro.gruppo, checked: !!attiva, onchange: e => alCambio(e.target.checked),
  }), h('span', {}, etichetta));
}

function sposta(elenco, elemento, passo) {
  const da = elenco.indexOf(elemento), a = da + passo;
  if (a < 0 || a >= elenco.length) return;
  elenco.splice(da, 1);
  elenco.splice(a, 0, elemento);
}
const frecce = (nome, elenco, elemento, azione) => [
  bottone('↑', () => azione(-1), 'freccia', { 'aria-label': `Sposta su: ${nome}`, disabled: elenco[0] === elemento }),
  bottone('↓', () => azione(1), 'freccia', { 'aria-label': `Sposta giù: ${nome}`, disabled: elenco.at(-1) === elemento }),
];

const pulita = data => (data || '').trim();
function nomeVoce(voce) {
  const primo = ['titolo', 'categoria', 'lingua', 'testo'].map(c => voce[c]?.it).find(Boolean) || 'Senza titolo';
  const date = [pulita(voce.inizio), voce.incorso ? 'in corso' : pulita(voce.fine || voce.data)].filter(Boolean).join(' – ');
  return [primo, [voce.ente?.it || voce.elenco?.it || voce.livello?.it, date].filter(Boolean).join(', ')];
}
const etichettaVoce = voce => { const [a, b] = nomeVoce(voce); return b ? `${a} (${b})` : a; };

// ---------------------------------------------------------------- Foto
function scegliFoto(testo, poi) {
  const file = h('input', { type: 'file', accept: 'image/jpeg,image/png', hidden: true });
  file.addEventListener('change', async () => {
    try {
      // Ridisegnata dal browser: raddrizzata, piu' leggera e senza posizione GPS.
      const immagine = await createImageBitmap(file.files[0]);
      const scala = Math.min(1, 1200 / Math.max(immagine.width, immagine.height));
      const tela = h('canvas', { width: Math.round(immagine.width * scala), height: Math.round(immagine.height * scala) });
      const disegno = tela.getContext('2d');
      disegno.fillStyle = '#fff';
      disegno.fillRect(0, 0, tela.width, tela.height);
      disegno.drawImage(immagine, 0, 0, tela.width, tela.height);
      const jpg = await new Promise(fine => tela.toBlob(fine, 'image/jpeg', 0.92));
      await chiama('/api/foto', jpg, 'image/jpeg');
      S.foto = true;
      avvisa('foto');
      poi();
    } catch (errore) {
      avvisa('foto', errore instanceof DOMException ? 'Non riesco ad aprire questa immagine: usa un file JPG o PNG.' : errore.message);
    }
  });
  return h('span', {}, bottone(testo, () => file.click()), file);
}

// ---------------------------------------------------------------- Pagina: candidature
const trova = (elenco, id) => elenco.find(x => x.id === id);
const nomeCandidatura = c => [c.azienda, c.posizione].filter(Boolean).join(', ') || 'Senza nome';

function paginaCandidature() {
  const elenco = S.cv.candidature;
  return h('div', { class: 'colonna' },
    h('div', { class: 'testata' }, h('h1', {}, 'Candidature'),
      h('a', { class: 'bottone primario', href: '#nuova' }, 'Nuova candidatura')),
    h('p', {}, 'Una per annuncio: parti da un ambito, il CV è già impostato e ritocchi solo quello che serve.'),
    h('div', { class: 'elenco' }, elenco.map(c => h('div', { class: 'cartella' },
      h('div', {}, h('a', { href: `#candidature/${c.id}` }, nomeCandidatura(c)),
        h('span', { class: 'sotto' }, `Ambito ${trova(S.cv.ambiti, c.ambito).nome} · in ${c.lingue.map(l => LINGUE[l].toLowerCase()).join(' e ')}`)),
      bottone('Elimina', () => {
        if (!confirm(`Eliminare la candidatura "${nomeCandidatura(c)}"? I PDF già creati restano nella cartella.`)) return;
        S.cv.candidature = S.cv.candidature.filter(x => x !== c);
        cambiato(); disegna();
      }, 'lieve pericolo', { 'aria-label': `Elimina ${nomeCandidatura(c)}` })))));
}

function identificatore(testo) {
  const base = testo.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().match(/[a-z0-9]+/g)?.join('-').slice(0, 60).replace(/-$/, '') || 'cv';
  const usati = new Set([...S.cv.ambiti, ...S.cv.candidature].map(x => x.id));
  let id = base;
  for (let n = 2; usati.has(id); n++) id = `${base}-${n}`;
  return id;
}

function creaAmbito(nome, modello) {
  const ambito = { ...copia(modello), id: identificatore(nome), nome };
  S.cv.ambiti.push(ambito);
  return ambito;
}

function paginaNuova() {
  const c = { azienda: '', posizione: '', note: '', lingue: ['it'] };
  let ambito = null, nomeNuovo = '', modello = S.cv.ambiti[0];
  const foto = {};
  const sezioneFoto = h('fieldset'), nuovo = h('div', { class: 'campi', hidden: true });
  const errore = h('p', { role: 'alert', class: 'aiuto' });

  const testo = (etichetta, chiave, altro = {}) => {
    const input = h(altro.righe ? 'textarea' : 'input', { rows: altro.righe, oninput: e => { c[chiave] = e.target.value; } });
    return h('label', { class: 'campo' + (altro.righe ? ' largo' : '') }, etichetta, input);
  };
  function mostraFoto() {
    const base = (ambito === 'nuovo' ? modello : ambito)?.foto || {};
    sezioneFoto.replaceChildren(h('legend', {}, '3. Vuoi inserire la foto?'),
      ...c.lingue.map(l => h('div', { class: 'scelte', role: 'radiogroup', 'aria-label': `Foto nel CV in ${LINGUE[l].toLowerCase()}` },
        c.lingue.length > 1 && h('span', { style: 'min-width:5rem' }, LINGUE[l]),
        [['Sì', true], ['No', false]].map(([nome, valore]) =>
          casella(nome, (foto[l] ?? !!base[l]) === valore, () => { foto[l] = valore; mostraFoto(); }, { gruppo: `foto-${l}` })))),
      !S.foto && c.lingue.some(l => foto[l] ?? base[l])
        ? h('div', { class: 'azioni' }, h('span', {}, 'Non hai ancora caricato una foto.'), scegliFoto('Carica la foto', mostraFoto)) : '');
  }
  function scegliAmbito(valore) { ambito = valore; nuovo.hidden = valore !== 'nuovo'; mostraFoto(); }

  nuovo.append(
    h('label', { class: 'campo' }, 'Nome del nuovo ambito', h('input', { oninput: e => { nomeNuovo = e.target.value; } })),
    h('label', { class: 'campo' }, 'Parti dalle scelte di', h('select', {
      onchange: e => { modello = trova(S.cv.ambiti, e.target.value); mostraFoto(); },
    }, S.cv.ambiti.map(a => h('option', { value: a.id }, a.nome)))));

  const scheda = (valore, titolo, nota) => h('label', { class: 'ambito' },
    h('input', { type: 'radio', name: 'ambito', onchange: () => scegliAmbito(valore) }),
    h('span', {}, h('strong', {}, titolo), nota && h('span', { class: 'aiuto' }, ` ${nota}`)));
  mostraFoto();

  return h('form', {
    class: 'colonna', onsubmit: e => {
      e.preventDefault();
      if (!ambito) return errore.replaceChildren('Scegli l’ambito.');
      if (ambito === 'nuovo' && !nomeNuovo.trim()) return errore.replaceChildren('Dai un nome al nuovo ambito.');
      if (!c.azienda.trim() && !c.posizione.trim()) return errore.replaceChildren('Scrivi almeno l’azienda o la posizione.');
      if (!c.lingue.length) return errore.replaceChildren('Scegli almeno una lingua.');
      const base = ambito === 'nuovo' ? creaAmbito(nomeNuovo.trim(), modello) : ambito;
      const candidatura = { id: identificatore(`${c.azienda} ${c.posizione}`), ambito: base.id, ...c, modifiche: {} };
      S.cv.candidature.unshift(candidatura);
      const scelte = scelteDi(candidatura, true);
      for (const l of c.lingue) if (l in foto) scelte.scriviIn('foto', l, foto[l]);
      cambiato();
      location.hash = `candidature/${candidatura.id}`;
    },
  },
  h('h1', {}, 'Nuova candidatura'),
  h('fieldset', {}, h('legend', {}, '1. Per quale ambito ti candidi?'),
    S.cv.ambiti.map(a => scheda(a, a.nome, a.ruolo?.it)), scheda('nuovo', 'Nuovo ambito', 'per un tipo di lavoro diverso'), nuovo),
  h('fieldset', {}, h('legend', {}, '2. Qual è l’annuncio?'),
    h('div', { class: 'campi' }, testo('Azienda', 'azienda'), testo('Posizione', 'posizione'), testo('Link o note (restano solo qui)', 'note', { righe: 2 })),
    h('div', { class: 'scelte', role: 'group', 'aria-label': 'Lingua del CV' }, h('span', { class: 'etichetta' }, 'Lingua del CV'),
      Object.entries(LINGUE).map(([l, nome]) => casella(nome, c.lingue.includes(l), si => {
        c.lingue = Object.keys(LINGUE).filter(x => (x === l ? si : c.lingue.includes(x)));
        mostraFoto();
      })))),
  sezioneFoto,
  h('div', { class: 'azioni' }, h('button', { class: 'primario' }, 'Crea candidatura'), h('a', { class: 'bottone', href: '#candidature' }, 'Annulla'), errore));
}

// ---------------------------------------------------------------- Scelte di un ambito o di una candidatura
/** Per un ambito scrive nell'ambito; per una candidatura salva solo le differenze. */
function scelteDi(documento, candidatura) {
  if (!candidatura) return {
    leggi: chiave => documento[chiave],
    scrivi: (chiave, valore) => { documento[chiave] = valore; },
    scriviIn: (chiave, parte, valore) => { documento[chiave] = { ...documento[chiave], [parte]: valore }; },
    diverso: () => false,
  };
  const base = () => trova(S.cv.ambiti, documento.ambito);
  const mie = documento.modifiche ||= {};
  const aParti = ['voci', 'foto', 'anagrafica', 'privacy'];
  // Chi non ha scelto un template usa quello predefinito.
  const dellAmbito = chiave => base()[chiave] ?? (chiave === 'template' ? S.template_predefinito : undefined);
  return {
    leggi: chiave => aParti.includes(chiave) ? { ...base()[chiave], ...mie[chiave] } : mie[chiave] ?? base()[chiave],
    scrivi(chiave, valore) {
      if (uguali(valore, dellAmbito(chiave))) delete mie[chiave]; else mie[chiave] = valore;
    },
    scriviIn(chiave, parte, valore) {
      const nuove = { ...mie[chiave], [parte]: valore };
      if (uguali(valore, base()[chiave]?.[parte])) delete nuove[parte];
      if (Object.keys(nuove).length) mie[chiave] = nuove; else delete mie[chiave];
    },
    diverso: (chiave, parte) => parte ? parte in (mie[chiave] || {}) : chiave in mie,
    ripristina(chiave, parte) {
      if (!parte) delete mie[chiave];
      else { delete mie[chiave][parte]; if (!Object.keys(mie[chiave]).length) delete mie[chiave]; }
      cambiato(); disegna();
    },
  };
}

// ---------------------------------------------------------------- Pezzi comuni alle pagine
/** Dove ci si trova. `strada` e' un elenco di [nome, indirizzo]; l'ultimo e' la pagina attuale. */
function percorso(strada, dettaglio) {
  return h('nav', { class: 'percorso', 'aria-label': 'Dove ti trovi' }, strada.map(([nome, indirizzo], i) => [
    i ? h('span', { 'aria-hidden': 'true' }, '›') : '',
    indirizzo ? h('a', { href: indirizzo }, nome) : h('strong', { 'aria-current': 'page' }, nome)]),
  dettaglio && h('span', { class: 'dettaglio' }, dettaglio));
}

/** Ridisegna una parte della pagina senza far perdere il punto a chi usa la tastiera. */
function tenendoIlFuoco(contenitore, disegno) {
  const chiave = contenitore.contains(document.activeElement) && document.activeElement.dataset.k;
  disegno();
  if (chiave) contenitore.querySelector(`[data-k="${CSS.escape(chiave)}"]:not(:disabled)`)?.focus();
}
const conChiave = (el, chiave) => { (el.matches('label') ? el.querySelector('input') : el).dataset.k = chiave; return el; };

const schedaScelta = {};   // scheda aperta per ogni ambito o candidatura
const sezioneAperta = {};  // e sezione aperta, una per volta

/** Un ambito o una candidatura: percorso, schede e, accanto, l'anteprima. */
function paginaDocumento({ documento, intestazione, schede, foglio }) {
  const corpo = h('div', { class: 'corpo-scheda' });
  const linguette = h('div', { class: 'linguette', role: 'tablist' });
  schede = { ...schede, guida: ['Linee guida', () => schedaGuida(foglio, vai)] };
  const nomeLinguetta = k => {
    const quante = k === 'guida' && foglio.guida?.filter(g => g.stato === 'attenzione').length;
    return schede[k][0] + (quante ? ` · ${quante}` : '');
  };
  function mostra(chiave) {
    schedaScelta[documento.id] = chiave;
    linguette.replaceChildren(...Object.keys(schede).map(k => bottone(nomeLinguetta(k), () => tenendoIlFuoco(linguette, () => mostra(k)), '',
      { role: 'tab', 'aria-selected': String(k === chiave), 'data-k': k })));
    corpo.replaceChildren(...[schede[chiave][1]()].flat());
  }
  /** Porta dove si corregge: una scheda di questa pagina oppure "I miei dati". */
  function vai(scheda, sezione) {
    if (scheda === 'dati') { location.hash = `dati/${sezione}`; return; }
    if (sezione) sezioneAperta[documento.id] = sezione;
    mostra(scheda);
    (corpo.querySelector('.sezione.aperta .apri') || linguette.querySelector('[aria-selected=true]')).focus();
  }
  // Le altre schede non si ridisegnano: chi sta scrivendo perderebbe il cursore.
  foglio.alAggiornamento = () => {
    linguette.querySelector('[data-k=guida]').textContent = nomeLinguetta('guida');
    if (schedaScelta[documento.id] === 'guida') tenendoIlFuoco(corpo, () => corpo.replaceChildren(schedaGuida(foglio, vai)));
  };
  mostra(schedaScelta[documento.id] in schede ? schedaScelta[documento.id] : Object.keys(schede)[0]);
  return h('div', { class: 'con-anteprima' },
    h('div', {}, h('div', { class: 'cima' }, intestazione, linguette), h('div', { class: 'colonna' }, corpo)), foglio);
}

/** Segno che una scelta vale solo per questa candidatura, con il comando per tornare all'ambito. */
const segnoDiverso = (scelte, chiave, parte) => scelte.diverso(chiave, parte) && h('span', { class: 'cambiata' }, 'Solo qui',
  bottone('Ripristina', () => scelte.ripristina(chiave, parte), 'lieve', { 'aria-label': 'Ripristina dall’ambito' }));

// ---------------------------------------------------------------- Scheda: contenuti
function schedaContenuti(documento, scelte) {
  const contenitore = h('div', { class: 'contenuti' });
  const puntiAperti = new Set();
  const testo = (etichetta, chiave, righe) => campoTradotto(etichetta, copia(scelte.leggi(chiave) || {}), t => scelte.scrivi(chiave, copia(t)), { righe });

  function quante(chiave) {
    if (chiave === 'profilo') return scelte.leggi('profilo')?.it?.trim() ? 'un testo' : 'vuoto: non compare';
    const voci = S.cv.archivio[chiave] || [];
    if (!voci.length) return 'nessuna voce: non compare';
    const scelti = voci.filter(v => scelte.leggi('voci')?.[chiave]?.includes(v.id)).length;
    return scelti ? `${scelti} ${scelti === 1 ? 'voce' : 'voci'} su ${voci.length}` : 'nessuna voce scelta: non compare';
  }

  function schedaVoce(chiave, voce, voci) {
    const scelti = scelte.leggi('voci')?.[chiave] || [];
    const nascosti = scelte.leggi('punti_nascosti') || [];
    const presente = scelti.includes(voce.id);
    const [titolo, sotto] = nomeVoce(voce);
    const punti = voce.punti || [];
    const visibili = punti.filter(p => !nascosti.includes(p.id)).length;
    return h('div', { class: 'scheda-voce' + (presente ? ' presente' : '') },
      h('label', {}, h('input', {
        type: 'checkbox', checked: presente, 'data-k': `voce-${voce.id}`, onchange: e => {
          const ids = new Set(scelti);
          if (e.target.checked) ids.add(voce.id); else ids.delete(voce.id);
          scelte.scriviIn('voci', chiave, voci.map(v => v.id).filter(id => ids.has(id)));
          cambiato(); ridisegna();
        },
      }), h('span', {}, h('strong', {}, titolo), sotto && h('span', { class: 'sotto' }, sotto))),
      presente && punti.length ? h('details', {
        open: puntiAperti.has(voce.id), ontoggle: e => { if (e.target.open) puntiAperti.add(voce.id); else puntiAperti.delete(voce.id); },
      }, h('summary', { 'data-k': `punti-${voce.id}` }, `Punti: ${visibili} su ${punti.length}`), h('div', { class: 'punti' }, punti.map(p =>
        conChiave(casella(p.testo?.it || 'Punto vuoto', !nascosti.includes(p.id), si => {
          const ora = scelte.leggi('punti_nascosti') || [];
          scelte.scrivi('punti_nascosti', si ? ora.filter(x => x !== p.id) : [...ora, p.id]);
          cambiato(); ridisegna();
        }), `punto-${p.id}`)))) : '');
  }

  function dentro(chiave) {
    if (chiave === 'ruolo') return testo('Ruolo', 'ruolo');
    if (chiave === 'profilo') return testo('Testo del profilo', 'profilo', 4);
    const voci = S.cv.archivio[chiave] || [];
    return [voci.map(v => schedaVoce(chiave, v, voci)),
      h('p', { class: 'aiuto' }, h('a', { href: `#dati/${chiave}` }, voci.length ? 'Modifica i testi in I miei dati' : 'Aggiungi una voce in I miei dati'))];
  }

  /** Una riga: chiusa dice solo cosa contiene, aperta mostra le voci. */
  function riga(chiave, titolo, nota, numero, comandi) {
    const aperta = sezioneAperta[documento.id] === chiave;
    return h('section', { class: 'sezione' + (aperta ? ' aperta' : '') },
      h('div', { class: 'riga' },
        h('button', {
          type: 'button', class: 'apri', 'aria-expanded': String(aperta), 'data-k': `apri-${chiave}`,
          onclick: () => { sezioneAperta[documento.id] = aperta ? null : chiave; ridisegna(); },
        }, h('span', { class: 'numero' }, numero), h('span', { class: 'nome' }, titolo), h('span', { class: 'quante' }, nota)),
        comandi),
      aperta && h('div', { class: 'dentro' }, dentro(chiave)));
  }

  function ridisegna() { tenendoIlFuoco(contenitore, disegno); }
  function disegno() {
    const attive = scelte.leggi('sezioni') || [];
    const spente = Object.keys(S.schema.sezioni).filter(k => !attive.includes(k));
    const cambiaSezioni = nuove => { scelte.scrivi('sezioni', nuove); cambiato(); ridisegna(); };
    const titolo = k => S.schema.sezioni[k].titolo;

    contenitore.replaceChildren(
      h('div', { class: 'gruppo' }, riga('ruolo', 'Ruolo, sotto al nome', scelte.leggi('ruolo')?.it || 'vuoto: non compare', '', segnoDiverso(scelte, 'ruolo'))),
      h('div', { class: 'gruppo' },
        h('div', { class: 'testata' }, h('h2', {}, 'Nel CV'), segnoDiverso(scelte, 'sezioni')),
        h('p', { class: 'aiuto' }, 'In ordine di stampa. Apri una sezione per scegliere cosa mostrare.'),
        attive.map((k, i) => riga(k, titolo(k), quante(k), i + 1, [
          segnoDiverso(scelte, k === 'profilo' ? 'profilo' : 'voci', k === 'profilo' ? undefined : k),
          frecce(titolo(k), attive, k, passo => { const nuove = [...attive]; sposta(nuove, k, passo); cambiaSezioni(nuove); })
            .map((b, n) => conChiave(b, `sposta${n}-${k}`)),
          bottone('Togli', () => cambiaSezioni(attive.filter(x => x !== k)), 'lieve', { 'aria-label': `Togli dal CV: ${titolo(k)}` })]))),
      scelte.diverso('punti_nascosti') ? h('p', {}, 'Hai cambiato i punti da mostrare. ', segnoDiverso(scelte, 'punti_nascosti')) : '',
      spente.length ? h('div', { class: 'gruppo spente' }, h('h2', {}, 'Non nel CV'), spente.map(k => h('div', { class: 'riga' },
        h('span', { class: 'nome' }, titolo(k)),
        h('span', { class: 'quante' }, k === 'profilo' ? '' : S.cv.archivio[k]?.length ? `${S.cv.archivio[k].length} in I miei dati` : 'ancora vuota'),
        bottone('Aggiungi', () => {
          if (k !== 'profilo' && !scelte.leggi('voci')?.[k]?.length) scelte.scriviIn('voci', k, (S.cv.archivio[k] || []).map(v => v.id));
          sezioneAperta[documento.id] = k;
          cambiaSezioni([...attive, k]);
        }, 'lieve', { 'aria-label': `Aggiungi al CV: ${titolo(k)}` })))) : '');
  }
  disegno();
  return contenitore;
}

// ---------------------------------------------------------------- Scheda: aspetto
const templateDi = scelte => scelte.leggi('template') || S.template_predefinito;
const nomeTemplate = id => trova(S.template, id)?.nome || `${id} (non c’è più)`;

function schedaAspetto(scelte, lingue, foglio) {
  const contenitore = h('div', { class: 'contenuti' });
  const opzione = (titolo, chiave, nota) => h('div', { class: 'opzione' },
    h('span', {}, h('strong', {}, titolo), nota && h('span', { class: 'sotto' }, nota)),
    h('div', { class: 'scelte' }, lingue().map(l => conChiave(casella(LINGUE[l], scelte.leggi(chiave)?.[l], si => {
      scelte.scriviIn(chiave, l, si); cambiato(); foglio.comandi(); tenendoIlFuoco(contenitore, disegno);
    }), `${chiave}-${l}`))));
  function disegno() {
    const attuale = templateDi(scelte);
    contenitore.replaceChildren(
      h('div', { class: 'gruppo' },
        h('div', { class: 'testata' }, h('h2', {}, 'Template'), segnoDiverso(scelte, 'template')),
        h('p', { class: 'aiuto' }, 'Cambia solo la grafica: i contenuti restano gli stessi. ', h('a', { href: '#template' }, 'Aggiungi il tuo')),
        h('div', { class: 'template-scelte' }, S.template.map(t => h('label', { class: 'ambito' },
          h('input', {
            type: 'radio', name: 'template', checked: t.id === attuale, 'data-k': `template-${t.id}`,
            onchange: () => { scelte.scrivi('template', t.id); cambiato(); tenendoIlFuoco(contenitore, disegno); },
          }), h('span', {}, h('strong', {}, t.nome), t.nota && h('span', { class: 'sotto' }, t.nota)))),
        trova(S.template, attuale) ? '' : h('p', { class: 'errore' }, `Il template “${attuale}” non c’è più: scegline un altro.`))),
      h('div', { class: 'gruppo' }, h('h2', {}, 'Cosa aggiungere'),
        opzione('Foto', 'foto', !S.foto && 'Non l’hai ancora caricata: si fa in I miei dati.'),
        opzione('Data di nascita e nazionalità', 'anagrafica', 'Solo se richieste'),
        opzione('Autorizzazione privacy', 'privacy', 'Richiesta spesso in Italia')));
  }
  disegno();
  return contenitore;
}

// ---------------------------------------------------------------- Scheda: linee guida
const STATI_GUIDA = { ok: 'A posto', promemoria: 'Da ricordare', attenzione: 'Da sistemare' };

/** I controlli li fa cv.py mentre crea il PDF: qui si mostrano soltanto. */
function schedaGuida({ guida }, vai) {
  return h('div', { class: 'elenco' },
    h('p', { class: 'aiuto' }, 'Consigli controllati sul CV dell’anteprima, nella lingua che stai guardando. Non bloccano il PDF.'),
    guida ? guida.map((g, i) => h('div', { class: `linea-guida ${g.stato}` },
      h('div', {}, h('span', { class: 'stato' }, STATI_GUIDA[g.stato]), h('h2', {}, g.titolo), h('p', {}, g.testo)),
      g.vai && bottone(g.vai[0], () => vai(g.vai[1], g.vai[2]), '', { 'data-k': `guida-${i}` })))
      : h('p', {}, guida === null ? 'Prima correggi il problema indicato nell’anteprima.' : 'Preparo i controlli…'));
}

// ---------------------------------------------------------------- Anteprima
let staccaAnteprima = () => {};

/** Il foglio accanto al modulo: si aggiorna da solo. `richiesta(lingua)` dice quale CV generare. */
function anteprima({ lingue, richiesta, scelte }) {
  let lingua = lingue[0], generata = null, inCorso = false, ancora = false, attesa, viva = true;
  const foglio = h('div', { class: 'foglio' }, 'Preparo il CV…');
  const stato = h('span', { class: 'aiuto', role: 'status' });
  const scarica = h('a', { class: 'bottone primario', download: '', hidden: true }, 'Scarica PDF');
  const messaggi = h('div', { class: 'messaggi' });
  const scelteLingua = h('div', { class: 'scelte', role: 'radiogroup', 'aria-label': 'Lingua dell’anteprima' });
  const comandoFoto = h('div', { class: 'azioni' });
  const pannello = h('section', { class: 'anteprima', 'aria-label': 'Anteprima del PDF' },
    h('div', { class: 'comandi' }, scelteLingua, comandoFoto, stato, scarica), messaggi, foglio);

  function comandi() {
    if (!lingue.includes(lingua)) lingua = lingue[0];
    tenendoIlFuoco(scelteLingua, () => scelteLingua.replaceChildren(...lingue.length > 1 ? lingue.map(l =>
      conChiave(casella(LINGUE[l], l === lingua, () => { lingua = l; comandi(); genera(); }, { gruppo: 'lingua-anteprima' }), l)) : [LINGUE[lingua]]));
    if (scelte) tenendoIlFuoco(comandoFoto, () => comandoFoto.replaceChildren(conChiave(casella('Foto', scelte.leggi('foto')?.[lingua], si => {
      scelte.scriviIn('foto', lingua, si); cambiato(); comandi();
    }), 'foto'), S.foto || !scelte.leggi('foto')?.[lingua] ? '' : scegliFoto('Carica la foto', () => { comandi(); genera(); })));
  }

  /** Il foglio nuovo prende il posto del vecchio solo quando e' pronto, senza lampeggiare. */
  function mostra(url) {
    const nuovo = h('iframe', { title: 'Anteprima del CV', src: `${url}?${Date.now()}#view=FitH&navpanes=0&toolbar=0&pagemode=none` });
    const vecchi = [...pannello.querySelectorAll('iframe, .foglio')];
    nuovo.addEventListener('load', () => setTimeout(() => vecchi.forEach(v => v.remove()), 150));
    if (vecchi[0]?.matches('iframe')) nuovo.classList.add('arriva');
    pannello.append(nuovo);
    setTimeout(() => nuovo.classList.remove('arriva'), 400);
  }

  async function genera() {
    clearTimeout(attesa);
    if (inCorso) { ancora = true; return; }
    inCorso = true;
    pannello.classList.add('attesa');
    stato.textContent = 'Aggiorno…';
    try {
      await Promise.all(traduzioni);
      if (lingua === 'en') await traduci(tuttiITesti());
      await salva();
      const versione = modifiche;
      const esito = await chiama('/api/pdf', richiesta(lingua));
      if (!viva) return;
      generata = versione;
      if (!ancora) mostra(esito.url);
      stato.textContent = esito.pagine === 1 ? '1 pagina' : `${esito.pagine} pagine`;
      Object.assign(scarica, { href: esito.url, hidden: !scelte, title: esito.file });
      pannello.guida = esito.linee_guida;
      pannello.alAggiornamento?.();
      const lista = esito.da_rivedere;
      messaggi.replaceChildren(
        scelte && esito.pagine > 2 ? h('p', { class: 'nota' }, `${esito.pagine} pagine sono troppe: togli qualche voce.`) : '',
        esito.non_stampati.length ? h('p', { class: 'nota' }, h('strong', {}, 'Questo template non stampa: '), esito.non_stampati.join('; '), '.') : '',
        lista.length ? h('details', { class: 'nota' },
          h('summary', {}, lista.length === 1 ? 'Una traduzione da rileggere' : `${lista.length} traduzioni da rileggere`),
          h('ul', {}, lista.map(r => h('li', {}, r.sezione === 'scelte' ? `${r.dove}: ` : h('a', { href: `#dati/${r.sezione === 'dati' ? '' : `${r.sezione}/${r.id}`}` }, r.dove),
            r.sezione === 'scelte' ? '' : ': ', h('span', { lang: 'en' }, r.en))))) : '');
    } catch (errore) {
      if (!viva) return;
      generata = modifiche;
      stato.textContent = '';
      scarica.hidden = true;
      pannello.guida = null;
      pannello.alAggiornamento?.();
      messaggi.replaceChildren(h('p', { class: 'nota grave', role: 'alert' }, errore.message));
    } finally {
      inCorso = false;
      pannello.classList.remove('attesa');
      if (ancora && viva) { ancora = false; genera(); }
    }
  }
  const prenota = () => { clearTimeout(attesa); attesa = setTimeout(() => { if (generata !== modifiche) genera(); }, 1200); };
  document.addEventListener('cambiato', prenota);
  staccaAnteprima = () => { viva = false; clearTimeout(attesa); document.removeEventListener('cambiato', prenota); };
  comandi();
  genera();
  return Object.assign(pannello, { comandi, genera, aggiornaLingue(nuove) { lingue = nuove; comandi(); genera(); } });
}

function paginaCandidatura(id) {
  const c = trova(S.cv.candidature, id);
  if (!c) return paginaCandidature();
  const scelte = scelteDi(c, true);
  const foglio = anteprima({ lingue: c.lingue, scelte, richiesta: lingua => ({ id: c.id, lingua }) });
  const intestazione = h('div');
  const intitola = () => intestazione.replaceChildren(percorso([['Candidature', '#candidature'], [nomeCandidatura(c)]], `Ambito: ${trova(S.cv.ambiti, c.ambito).nome}`));
  const aggiorna = chiave => v => { c[chiave] = v; intitola(); };
  intitola();
  const annuncio = () => h('div', { class: 'campi' },
    campoSemplice('Azienda', c.azienda, aggiorna('azienda')), campoSemplice('Posizione', c.posizione, aggiorna('posizione')),
    h('label', { class: 'campo' }, 'Ambito', h('select', {
      onchange: e => { c.ambito = e.target.value; cambiato(); disegna(); },
    }, S.cv.ambiti.map(a => h('option', { value: a.id, selected: a.id === c.ambito }, a.nome)))),
    h('div', { class: 'campo' }, h('span', { class: 'etichetta' }, 'Lingua del CV'), h('div', { class: 'scelte' }, Object.entries(LINGUE).map(([l, nome]) =>
      casella(nome, c.lingue.includes(l), si => {
        const nuove = Object.keys(LINGUE).filter(x => (x === l ? si : c.lingue.includes(x)));
        if (!nuove.length) return disegna();
        c.lingue = nuove; cambiato(); foglio.aggiornaLingue(nuove);
      })))),
    campoSemplice('Link o note (restano solo qui)', c.note, aggiorna('note'), { righe: 2, largo: true }));
  return paginaDocumento({
    documento: c, intestazione, foglio, schede: {
      contenuti: ['Contenuti', () => [h('p', { class: 'aiuto' }, 'Quello che cambi qui vale solo per questa candidatura.'), schedaContenuti(c, scelte)]],
      aspetto: ['Aspetto', () => schedaAspetto(scelte, () => c.lingue, foglio)],
      annuncio: ['Annuncio', annuncio],
    },
  });
}

// ---------------------------------------------------------------- Pagina: ambiti
function paginaAmbiti(id) {
  const ambito = trova(S.cv.ambiti, id);
  if (!ambito) return elencoAmbiti();
  const scelte = scelteDi(ambito, false);
  const usato = S.cv.candidature.filter(c => c.ambito === ambito.id).length;
  const foglio = anteprima({ lingue: Object.keys(LINGUE), scelte, richiesta: lingua => ({ id: ambito.id, lingua }) });
  const intestazione = h('div');
  const intitola = () => intestazione.replaceChildren(percorso([['Ambiti', '#ambiti'], [ambito.nome]],
    usato ? `Vale anche per ${usato === 1 ? 'una candidatura' : `${usato} candidature`}` : ''));
  intitola();
  const nome = () => h('div', { class: 'contenuti' },
    campoSemplice('Nome dell’ambito', ambito.nome, v => { ambito.nome = v; intitola(); }),
    h('div', {}, bottone('Elimina ambito', () => {
      if (!confirm(`Eliminare l’ambito "${ambito.nome}"? Le tue esperienze restano in "I miei dati".`)) return;
      S.cv.ambiti = S.cv.ambiti.filter(a => a !== ambito);
      cambiato(); location.hash = 'ambiti';
    }, 'pericolo', { disabled: usato > 0 || S.cv.ambiti.length === 1 }),
    usato ? h('p', { class: 'aiuto' }, 'Non si può eliminare finché lo usano delle candidature.') : ''));
  return paginaDocumento({
    documento: ambito, intestazione, foglio, schede: {
      contenuti: ['Contenuti', () => schedaContenuti(ambito, scelte)],
      aspetto: ['Aspetto', () => schedaAspetto(scelte, () => Object.keys(LINGUE), foglio)],
      nome: ['Nome', nome],
    },
  });
}

function elencoAmbiti() {
  return h('div', { class: 'colonna' },
    h('div', { class: 'testata' }, h('h1', {}, 'Ambiti'), bottone('Nuovo ambito', () => {
      const modello = S.cv.ambiti[0];
      const nome = prompt(`Nome del nuovo ambito (parte dalle scelte di "${modello.nome}"):`)?.trim();
      if (!nome) return;
      const nuovo = creaAmbito(nome, modello);
      cambiato();
      location.hash = `ambiti/${nuovo.id}`;
    }, 'primario')),
    h('p', {}, 'Un ambito è un CV già impostato per un tipo di lavoro: quali esperienze mostrare, in che ordine e con quale grafica. Ogni candidatura parte da qui.'),
    h('div', { class: 'elenco' }, S.cv.ambiti.map(a => {
      const usato = S.cv.candidature.filter(c => c.ambito === a.id).length;
      return h('a', { class: 'cartella', href: `#ambiti/${a.id}` }, h('strong', {}, a.nome),
        h('span', { class: 'sotto' }, [a.ruolo?.it, `template ${nomeTemplate(a.template || S.template_predefinito)}`,
          usato && `${usato} ${usato === 1 ? 'candidatura' : 'candidature'}`].filter(Boolean).join(' · ')));
    })));
}

// ---------------------------------------------------------------- Pagina: template
let templateInSospeso = false;

function paginaTemplate(id) {
  if (trova(S.template, id)) return editorTemplate(trova(S.template, id));
  const usi = t => [...S.cv.ambiti.map(a => [a.nome, a.template || S.template_predefinito]),
    ...S.cv.candidature.map(c => [nomeCandidatura(c), c.modifiche?.template])].filter(([, x]) => x === t.id).map(([nome]) => nome);
  const file = h('input', { type: 'file', accept: '.tex,.zip', hidden: true });
  file.addEventListener('change', async () => {
    const scelto = file.files[0];
    file.value = '';
    try {
      const risposta = await fetch('/api/template/carica', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream', 'X-Nome': encodeURIComponent(scelto.name) }, body: scelto });
      const esito = await risposta.json();
      if (!risposta.ok) throw new Error(esito.errore);
      apriTemplate(esito);
    } catch (errore) { avvisa('template', errore.message); }
  });
  return h('div', { class: 'colonna' },
    h('div', { class: 'testata' }, h('h1', {}, 'Template'), h('span', {}, bottone('Carica un template', () => file.click(), 'primario', { disabled: S.esempio }), file)),
    h('p', {}, 'Il template decide solo la grafica del CV. Puoi portare il tuo, scritto in LaTeX: un file .tex oppure lo .zip che si scarica da Overleaf con Menu > Source.'),
    S.esempio && h('p', { class: 'aiuto' }, 'Per caricare un template crea prima il tuo CV, con il pulsante in alto.'),
    h('div', { class: 'elenco' }, S.template.map(t => {
      const usato = usi(t);
      return h('div', { class: 'cartella' }, h('div', {}, h('a', { href: `#template/${t.id}` }, t.nome), t.mio && h('span', { class: 'cambiata' }, 'Tuo'),
        t.nota && h('span', { class: 'sotto' }, t.nota), usato.length ? h('span', { class: 'sotto' }, `Usato da: ${usato.join(', ')}`) : ''),
      h('div', { class: 'azioni' }, bottone('Duplica', () => duplica(t), 'lieve', { disabled: S.esempio, 'aria-label': `Duplica ${t.nome}` }),
        t.mio && bottone('Elimina', async () => {
          if (!confirm(`Eliminare il template "${t.nome}" e tutti i suoi file?`)) return;
          try { await salva(); S.template = (await chiama('/api/template/elimina', { id: t.id })).template; avvisa('template'); disegna(); } catch (errore) { avvisa('template', errore.message); }
        }, 'lieve pericolo', { disabled: usato.length > 0, title: usato.length ? 'È in uso' : null, 'aria-label': `Elimina ${t.nome}` })));
    })));
}

function apriTemplate({ id, template }) {
  S.template = template;
  avvisa('template');
  location.hash = `template/${id}`;
}
async function duplica(t) {
  const nome = prompt('Nome del nuovo template:', `${t.nome} mio`)?.trim();
  if (!nome) return;
  try { apriTemplate(await chiama('/api/template/duplica', { id: t.id, nome })); } catch (errore) { avvisa('template', errore.message); }
}

const BLOCCHI = {
  '%> sezioni': ['Ripete per ogni sezione del CV', '%> sezioni\n\\section{<<sezione>>}\n\n%> fine\n'],
  '%> voci': ['Dentro sezioni: ripete per ogni voce', '%> voci\n<<titolo>>, <<dove>>, <<date>>\n\n<<testo>>\n%> fine\n'],
  '%> punti': ['Dentro voci: ripete per ogni punto', '%> se punti\n\\begin{itemize}\n%> punti\n\\item <<punto>>\n%> fine\n\\end{itemize}\n%> fine\n'],
  '%> contatti': ['Ripete per ogni contatto compilato', '%> contatti\n<<etichetta>>: <<valore>>\n\n%> fine\n'],
  '%> se': ['Mostra solo se il campo è compilato', '%> se foto\n\n%> fine\n'],
};
const TITOLI_SEGNAPOSTO = { '': 'Ovunque', contatti: 'Dentro contatti', sezioni: 'Dentro sezioni', voci: 'Dentro voci', punti: 'Dentro punti' };

function editorTemplate(t) {
  const pagina = h('div', { class: 'con-anteprima' }, h('div', { class: 'colonna' }, 'Apro il template…'));
  const viva = () => pagina.isConnected;
  chiama(`/api/template/${t.id}`).then(dati => { if (viva()) costruisci(dati); })
    .catch(errore => { if (viva()) pagina.firstChild.replaceChildren(percorso([['Template', '#template'], [t.nome]]), h('p', { class: 'errore', role: 'alert' }, errore.message)); });

  function costruisci(dati) {
    let nome = dati.principale, timer, salvataggio = Promise.resolve();
    const documenti = [...S.cv.ambiti.map(a => [a.id, a.nome]), ...S.cv.candidature.map(c => [c.id, nomeCandidatura(c)])];
    let prova = documenti[0][0];
    const area = h('textarea', { class: 'codice', wrap: 'off', spellcheck: 'false', readOnly: !dati.mio, 'aria-label': 'Codice del template' });
    const numeri = h('pre', { class: 'numeri', 'aria-hidden': 'true' });
    const problemi = h('div', { class: 'elenco', role: 'status' });
    const foglio = anteprima({ lingue: Object.keys(LINGUE), richiesta: lingua => ({ id: prova, lingua, template: t.id }) });

    function numera() {
      const righe = area.value.split('\n').length;
      if (numeri.childElementCount !== righe) numeri.replaceChildren(...Array.from({ length: righe }, (_, i) => h('span', {}, `${i + 1}\n`)));
      const guasti = new Set(dati.problemi.filter(p => p.file === nome).map(p => p.riga));
      [...numeri.children].forEach((n, i) => n.classList.toggle('guasto', guasti.has(i + 1)));
      numeri.scrollTop = area.scrollTop;
    }
    function apriFile(nuovo) { nome = nuovo; scelta.value = nuovo; area.value = dati.file[nome]?.testo ?? ''; numera(); area.scrollTop = 0; }
    function vaiAllaRiga(p) {
      if (p.file !== nome) apriFile(p.file);
      const righe = area.value.split('\n'), inizio = righe.slice(0, p.riga - 1).join('\n').length + (p.riga > 1 ? 1 : 0);
      area.focus();
      area.setSelectionRange(inizio, inizio + righe[p.riga - 1].length);
      area.scrollTop = (p.riga - 5) * parseFloat(getComputedStyle(area).lineHeight);
    }
    function mostraProblemi() {
      problemi.replaceChildren(...dati.problemi.map(p => h('p', { class: 'nota' + (p.riga ? ' grave' : '') },
        p.riga ? [bottone(`${p.file}, riga ${p.riga}`, () => vaiAllaRiga(p), 'lieve'), ' '] : '', p.testo)));
      numera();
    }
    function salvaFile() {
      const file = nome, testo = area.value;
      dati.file[file].testo = testo;
      salvataggio = salvataggio.then(async () => {
        try {
          const esito = await chiama('/api/template/salva', { id: t.id, file, testo, revisione: dati.file[file].revisione });
          dati.file[file].revisione = esito.revisione;
          dati.problemi = esito.problemi;
          if (dati.file[file].testo === testo) { templateInSospeso = false; $('salvataggio').textContent = 'Salvato'; }
          avvisa('template');
          if (!viva()) return;
          mostraProblemi();
          if (!dati.problemi.some(p => p.riga)) foglio.genera();
        } catch (errore) { $('salvataggio').textContent = 'Non salvato'; avvisa('template', errore.message); }
      });
    }
    area.addEventListener('input', () => {
      templateInSospeso = true;
      $('salvataggio').textContent = 'Salvataggio…';
      dati.file[nome].testo = area.value;
      numera();
      clearTimeout(timer);
      timer = setTimeout(salvaFile, 800);
    });
    // Uscendo dal riquadro si salva subito: cosi' non si perde niente cambiando file o pagina.
    area.addEventListener('change', () => { clearTimeout(timer); salvaFile(); });
    area.addEventListener('scroll', () => { numeri.scrollTop = area.scrollTop; });

    const inserisci = testo => { area.focus(); document.execCommand('insertText', false, testo); };
    const pulsante = (etichetta, testo, titolo) => h('button', { type: 'button', class: 'segnaposto', title: titolo, disabled: !dati.mio, onpointerdown: e => e.preventDefault(), onclick: () => inserisci(testo) }, etichetta);
    const scelta = h('select', { 'aria-label': 'File del template', onchange: e => apriFile(e.target.value) },
      Object.keys(dati.file).map(f => h('option', { value: f }, f === dati.principale ? `${f} (principale)` : f)));

    pagina.replaceChildren(h('div', {},
      h('div', { class: 'cima' }, percorso([['Template', '#template'], [t.nome]], dati.mio ? '' : 'Già pronto, non si modifica')),
      h('div', { class: 'colonna' },
        dati.mio ? '' : h('div', { class: 'azioni' }, bottone('Duplica e modifica', () => duplica(t), 'primario', { disabled: S.esempio })),
        dati.mio && h('details', { class: 'voce guida', open: dati.problemi.length > 0 }, h('summary', {}, 'Come si adatta un template'), h('ol', {},
          h('li', {}, 'Trova nel codice i testi finti dell’autore e sostituiscili con i segnaposto: il nome diventa <<nome>>, l’email <<email>>.'),
          h('li', {}, 'Tieni una sola sezione e una sola voce d’esempio, cancella le altre e racchiudile fra “%> sezioni”, “%> voci” e “%> fine”: si ripetono da sole.'),
          h('li', {}, 'Guarda l’anteprima: se qualcosa che hai scelto non viene stampato, compare un avviso.'))),
        problemi,
        h('div', { class: 'campi' }, h('label', { class: 'campo' }, 'File', scelta),
          h('label', { class: 'campo' }, 'Prova con', h('select', { onchange: e => { prova = e.target.value; foglio.genera(); } }, documenti.map(([id, n]) => h('option', { value: id }, n))))),
        h('div', { class: 'editor' }, numeri, area),
        dati.mio && h('div', { class: 'elenco' }, h('h2', {}, 'Segnaposto'), h('p', { class: 'aiuto' }, 'Un clic li inserisce dove si trova il cursore.'),
          h('div', { class: 'segnaposti' }, h('span', { class: 'sotto' }, 'Blocchi'), h('div', { class: 'azioni' }, Object.entries(BLOCCHI).map(([b, [titolo, testo]]) => pulsante(b, testo, titolo))),
            Object.entries(S.schema.segnaposto).map(([dove, campi]) => [h('span', { class: 'sotto' }, TITOLI_SEGNAPOSTO[dove]),
              h('div', { class: 'azioni' }, campi.map(c => pulsante(`<<${c}>>`, `<<${c}>>`)))]))))), foglio);
    apriFile(nome);
    mostraProblemi();
  }
  return pagina;
}

// ---------------------------------------------------------------- Pagina: i miei dati
function paginaDati(sezione, aperta) {
  if (!S.schema.sezioni[sezione]?.tipo) sezione = '';
  const voceIndice = (chiave, titolo, quante) => h('a', { href: `#dati/${chiave}`, 'aria-current': chiave === sezione && 'page' }, titolo, h('span', {}, chiave ? quante || '–' : ''));
  const indice = h('nav', { class: 'indice', 'aria-label': 'Sezioni del CV' }, voceIndice('', 'Contatti e foto'),
    Object.entries(S.schema.sezioni).filter(([, s]) => s.tipo).map(([k, s]) => voceIndice(k, s.titolo, S.cv.archivio[k]?.length)));
  return h('div', { class: 'con-indice' }, indice, h('div', { class: 'colonna' },
    h('div', { class: 'testata' }, h('p', { class: 'aiuto' }, 'Scrivi tutto una volta sola, in italiano. Cosa mostrare lo decidi in Ambiti e Candidature.'),
      casella('Mostra l’inglese', document.body.classList.contains('con-inglese'), si => document.body.classList.toggle('con-inglese', si))),
    sezione ? archivio(sezione, aperta) : contatti()));
}

function contatti() {
  const d = S.cv.dati;
  return h('div', { class: 'contenuti' }, h('h1', {}, 'Contatti e foto'),
    h('p', {}, 'I campi vuoti non compaiono nel CV.'),
    h('div', { class: 'campi' }, S.schema.dati.map(([campo, etichetta, genere]) => genere === 'tradotto'
      ? campoTradotto(etichetta, d[campo] ||= {}, () => {}) : campoSemplice(etichetta, d[campo], v => { d[campo] = v; }))),
    h('div', { class: 'elenco' }, h('h2', {}, 'Foto'),
      h('p', {}, 'Qui la carichi; se inserirla o no lo decidi in ogni ambito e in ogni candidatura.'),
      S.foto && h('div', {}, h('img', { class: 'ritratto', src: `/foto?${Date.now()}`, alt: 'La foto del CV' })),
      h('div', {}, scegliFoto(S.foto ? 'Cambia foto' : 'Carica la foto', disegna))));
}

function archivio(sezione, aperta) {
  const { titolo, tipo } = S.schema.sezioni[sezione];
  const voci = S.cv.archivio[sezione] ||= [];
  const aggiungi = () => {
    const voce = { id: nuovoId(sezione) };
    voci.unshift(voce);
    // Di partenza compare negli ambiti che mostrano gia' questa sezione.
    for (const a of S.cv.ambiti) if (a.sezioni.includes(sezione)) (a.voci[sezione] ||= []).unshift(voce.id);
    cambiato(); disegna(voce.id);
  };
  return h('div', { class: 'contenuti' },
    h('div', { class: 'testata' }, h('h1', {}, titolo), bottone('Aggiungi voce', aggiungi, 'primario')),
    voci.length ? h('div', { class: 'elenco' }, voci.map(v => editorVoce(sezione, tipo, voci, v, v.id === aperta)))
      : h('p', {}, 'Nessuna voce: finché è vuota, la sezione non compare nel CV.'));
}

// Come raggruppare i campi delle voci piu' lunghe.
const GRUPPI = [['Cosa', ['titolo', 'ente']], ['Dove e quando', ['luogo', 'inizio', 'fine', 'incorso']], ['Cosa hai fatto', ['testo', 'punti', 'link']]];

function editorVoce(sezione, tipo, voci, voce, aperta) {
  const riassunto = h('summary');
  const intitola = () => { const [a, b] = nomeVoce(voce); riassunto.replaceChildren(`${a} `, h('span', {}, b)); };
  const campo = ([campo, etichetta, genere]) => {
    if (genere === 'punti') return editorPunti(voce);
    if (genere === 'casella') return h('div', { class: 'campo', style: 'align-content:end;padding-bottom:.5rem' }, casella(etichetta, voce[campo], si => { voce[campo] = si; intitola(); cambiato(); }));
    if (genere === 'semplice') return campoSemplice(etichetta, voce[campo], v => { voce[campo] = v; intitola(); }, { esempio: ['inizio', 'fine', 'data'].includes(campo) ? 'es. 09/2025' : '' });
    const lungo = ['testo', 'elenco'].includes(campo);
    return campoTradotto(etichetta, voce[campo] ||= {}, intitola, { righe: lungo ? 2 : 0, largo: lungo || campo === 'titolo', nome: genere === 'nome' });
  };
  const schema = S.schema.campi[tipo];
  const campi = tipo === 'voce'
    ? GRUPPI.map(([nome, chiavi]) => h('fieldset', {}, h('legend', { class: 'legenda' }, nome), h('div', { class: 'campi' }, schema.filter(([c]) => chiavi.includes(c)).map(campo))))
    : h('div', { class: 'campi' }, schema.map(campo));
  const ambiti = h('div', { class: 'elenco' }, h('span', { class: 'legenda' }, 'Compare in'), h('div', { class: 'scelte' }, S.cv.ambiti.map(a =>
    casella(a.nome, a.sezioni.includes(sezione) && a.voci[sezione]?.includes(voce.id), si => {
      const attiva = a.sezioni.includes(sezione);
      const ids = new Set(attiva ? a.voci[sezione] : []);
      if (si) ids.add(voce.id); else ids.delete(voce.id);
      if (si && !attiva) a.sezioni.push(sezione);
      a.voci[sezione] = voci.map(v => v.id).filter(id => ids.has(id));
      cambiato();
    }))));
  const nome = nomeVoce(voce)[0];
  const azioni = h('div', { class: 'azioni' }, frecce(nome, voci, voce, passo => { sposta(voci, voce, passo); cambiato(); disegna(voce.id); }),
    bottone('Elimina voce', () => {
      if (!confirm(`Eliminare "${nomeVoce(voce)[0]}" da tutti i CV?`)) return;
      voci.splice(voci.indexOf(voce), 1);
      const via = new Set([voce.id, ...(voce.punti || []).map(p => p.id)]);
      for (const s of [...S.cv.ambiti, ...S.cv.candidature.map(c => c.modifiche || {})]) {
        if (s.voci?.[sezione]) s.voci[sezione] = s.voci[sezione].filter(id => !via.has(id));
        if (s.punti_nascosti) s.punti_nascosti = s.punti_nascosti.filter(id => !via.has(id));
      }
      cambiato(); disegna();
    }, 'lieve pericolo'));
  intitola();
  // Con lo stesso "name" il browser ne tiene aperta una per volta.
  return h('details', { class: 'voce', name: 'voce', id: `voce-${voce.id}`, open: !!aperta }, riassunto,
    h('div', { class: 'corpo' }, campi, ambiti, azioni));
}

function editorPunti(voce) {
  const contenitore = h('div', { class: 'elenco largo' });
  function ridisegna(fuoco) {
    const punti = voce.punti || [];
    contenitore.replaceChildren(h('span', { class: 'etichetta' }, 'Punti'),
      h('p', { class: 'aiuto' }, 'Uno per attività: verbo o attività, poi il risultato, con un numero se è reale.'),
      ...punti.map((p, i) => h('div', { class: 'punto' },
        campoTradotto(`Punto ${i + 1}`, p.testo ||= {}, () => {}, { righe: 1 }),
        h('div', { class: 'azioni' }, frecce(`punto ${i + 1}`, punti, p, passo => { sposta(punti, p, passo); cambiato(); ridisegna(); }),
          bottone('Elimina', () => { voce.punti = punti.filter(x => x !== p); cambiato(); ridisegna(); }, 'lieve pericolo', { 'aria-label': `Elimina punto ${i + 1}` })))),
      h('div', {}, bottone('Aggiungi punto', () => { (voce.punti ||= []).push({ id: nuovoId('punto'), testo: {} }); cambiato(); ridisegna(true); })));
    if (fuoco) [...contenitore.querySelectorAll('.punto')].at(-1).querySelector('textarea').focus();
  }
  ridisegna();
  return contenitore;
}

// ---------------------------------------------------------------- Navigazione
const SCHEDE = { dati: 'I miei dati', ambiti: 'Ambiti', candidature: 'Candidature', template: 'Template' };

function disegna(voceAperta) {
  const [scritta, primo, secondo] = location.hash.slice(1).split('/');
  // Chi non ha ancora scritto niente comincia dai propri dati.
  const pagina = scritta || (S.cv.dati.nome ? 'candidature' : 'dati');
  const aperta = typeof voceAperta === 'string' ? voceAperta : secondo;
  staccaAnteprima();
  staccaAnteprima = () => {};
  const attuale = pagina === 'nuova' || !(pagina in SCHEDE) ? 'candidature' : pagina;
  $('schede').replaceChildren(...Object.entries(SCHEDE).map(([k, nome]) => h('a', { href: `#${k}`, 'aria-current': k === attuale && 'page' }, nome)));
  $('pagina').replaceChildren(
    pagina === 'nuova' ? paginaNuova() : pagina === 'dati' ? paginaDati(primo || '', aperta)
      : pagina === 'ambiti' ? paginaAmbiti(primo) : pagina === 'template' ? paginaTemplate(primo) : primo ? paginaCandidatura(primo) : paginaCandidature());
  if (aperta) $(`voce-${aperta}`)?.scrollIntoView({ block: 'nearest' });
}

async function avvia() {
  try {
    S = await chiama('/api/cv');
  } catch (errore) {
    return avvisa('avvio', errore.message);
  }
  if (S.esempio) $('avvisi').append(h('div', { class: 'avviso' }, 'Stai guardando il CV di esempio, che finisce nella repo pubblica: non scriverci i tuoi dati.',
    bottone('Crea il mio CV', async () => {
      try { await salva(); await chiama('/api/nuovo', {}); location.hash = 'dati'; location.reload(); } catch (errore) { avvisa('nuovo', errore.message); }
    }, 'primario')));
  if (S.problema_traduttore) $('avvisi').append(h('div', { class: 'avviso' }, `L’inglese va scritto a mano. ${S.problema_traduttore}`));
  addEventListener('hashchange', () => { disegna(); if (!location.hash.split('/')[2]) scrollTo(0, 0); });
  disegna();
}
avvia();
