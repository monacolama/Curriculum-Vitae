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
addEventListener('beforeunload', e => { if (salvate !== modifiche) e.preventDefault(); });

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
  const conferma = bottone('Va bene così', () => { Object.assign(t, { rivista: true, da: t.it }); fatto(); });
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
    elenco.length ? h('div', {}, elenco.map(c => h('div', { class: 'candidatura' },
      h('a', { href: `#candidature/${c.id}` }, nomeCandidatura(c)),
      bottone('Elimina', () => {
        if (!confirm(`Eliminare la candidatura "${nomeCandidatura(c)}"? I PDF già creati restano nella cartella.`)) return;
        S.cv.candidature = S.cv.candidature.filter(x => x !== c);
        cambiato(); disegna();
      }, 'lieve pericolo'),
      h('p', { class: 'aiuto' }, `${trova(S.cv.ambiti, c.ambito).nome}, in ${c.lingue.map(l => LINGUE[l].toLowerCase()).join(' e ')}`))))
      : h('p', {}, 'Hai trovato un annuncio? Crea una candidatura: scegli l’ambito e il CV è già impostato, poi ritocchi solo quello che serve.'));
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
      generaSubito = true;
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
  return {
    leggi: chiave => aParti.includes(chiave) ? { ...base()[chiave], ...mie[chiave] } : mie[chiave] ?? base()[chiave],
    scrivi(chiave, valore) {
      if (uguali(valore, base()[chiave])) delete mie[chiave]; else mie[chiave] = valore;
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

function editorScelte(scelte) {
  const contenitore = h('div', { class: 'colonna', style: 'padding:0' });
  const ripristina = (chiave, parte) => scelte.diverso(chiave, parte) &&
    bottone('Ripristina dall’ambito', () => scelte.ripristina(chiave, parte), 'lieve');
  const segna = (el, chiave, parte) => { if (scelte.diverso(chiave, parte)) el.classList.add('diverso'); return el; };
  const testo = (etichetta, chiave, righe) => {
    const blocco = h('div', {}, campoTradotto(etichetta, copia(scelte.leggi(chiave) || {}), t => scelte.scrivi(chiave, copia(t)), { righe }), ripristina(chiave));
    return segna(blocco, chiave);
  };

  function ridisegna() {
    const attive = scelte.leggi('sezioni') || [];
    const tutte = Object.keys(S.schema.sezioni);
    const cambiaSezioni = nuove => { scelte.scrivi('sezioni', nuove); cambiato(); ridisegna(); };

    const sezione = chiave => {
      const { titolo } = S.schema.sezioni[chiave];
      const voci = S.cv.archivio[chiave] || [];
      const scelti = scelte.leggi('voci')?.[chiave] || [];
      const nascosti = scelte.leggi('punti_nascosti') || [];
      const dentro = h('div', { class: 'dentro' });
      if (chiave === 'profilo') dentro.append(testo('Testo del profilo', 'profilo', 4));
      else if (!voci.length) dentro.append(h('p', { class: 'aiuto' }, 'Ancora vuota, quindi non compare nel CV. ', h('a', { href: `#dati/${chiave}` }, 'Aggiungi una voce')));
      for (const voce of voci) {
        const presente = scelti.includes(voce.id);
        dentro.append(casella(etichettaVoce(voce), presente, si => {
          const ids = new Set(scelti);
          if (si) ids.add(voce.id); else ids.delete(voce.id);
          scelte.scriviIn('voci', chiave, voci.map(v => v.id).filter(id => ids.has(id)));
          cambiato(); ridisegna();
        }));
        if (presente && voce.punti?.length) dentro.append(h('div', { class: 'dentro' }, voce.punti.map(p =>
          casella(p.testo?.it || 'Punto vuoto', !nascosti.includes(p.id), si => {
            const ora = scelte.leggi('punti_nascosti') || [];
            scelte.scrivi('punti_nascosti', si ? ora.filter(x => x !== p.id) : [...ora, p.id]);
            cambiato(); ridisegna();
          }))));
      }
      return segna(h('div', { class: 'sezione' },
        h('div', { class: 'riga' },
          casella(titolo, true, () => cambiaSezioni(attive.filter(x => x !== chiave))),
          h('span', {}, ripristina('voci', chiave), frecce(titolo, attive, chiave, passo => {
            const nuove = [...attive]; sposta(nuove, chiave, passo); cambiaSezioni(nuove);
          }))), dentro), 'voci', chiave);
    };
    const spenta = chiave => h('div', { class: 'sezione' }, h('div', { class: 'riga' },
      casella(S.schema.sezioni[chiave].titolo, false, () => {
        if (chiave !== 'profilo' && !scelte.leggi('voci')?.[chiave]?.length)
          scelte.scriviIn('voci', chiave, (S.cv.archivio[chiave] || []).map(v => v.id));
        cambiaSezioni([...attive, chiave]);
      })));

    const opzione = (titolo, chiave) => h('div', { class: 'scelte' }, h('span', { style: 'min-width:16rem' }, titolo),
      Object.entries(LINGUE).map(([l, nome]) => casella(nome, scelte.leggi(chiave)?.[l], si => {
        scelte.scriviIn(chiave, l, si); cambiato();
      })));

    contenitore.replaceChildren(
      testo('Ruolo, sotto al nome', 'ruolo'),
      segna(h('div', {}, h('div', { class: 'testata' }, h('h2', {}, 'Cosa mostrare'), ripristina('sezioni')),
        h('p', { class: 'aiuto', style: 'margin:.25rem 0 .75rem' }, 'Togli la spunta a quello che non serve; le frecce cambiano l’ordine delle sezioni.'),
        attive.map(sezione), tutte.filter(k => !attive.includes(k)).map(spenta)), 'sezioni'),
      h('div', { class: 'elenco' }, h('h2', {}, 'Altri dettagli'),
        opzione('Data di nascita e nazionalità', 'anagrafica'), opzione('Autorizzazione privacy', 'privacy')),
      scelte.leggi('punti_nascosti')?.length && scelte.diverso('punti_nascosti')
        ? h('p', {}, 'Hai cambiato i punti da mostrare. ', ripristina('punti_nascosti')) : '');
  }
  ridisegna();
  return contenitore;
}

// ---------------------------------------------------------------- Anteprima
let generaSubito = false;
let staccaAnteprima = () => {};

function anteprima(documento, scelte, lingue) {
  let lingua = lingue[0], giro = 0, generata = null;
  const foglio = h('div', { class: 'foglio' }, 'Premi "Genera PDF" per vedere il CV.');
  const nota = h('p', { class: 'aiuto', role: 'status' });
  const rileggere = h('div');
  const scelteLingua = h('div', { class: 'scelte', role: 'radiogroup', 'aria-label': 'Lingua dell’anteprima' });
  const comandoFoto = h('div', { class: 'azioni' });
  const pannello = h('section', { class: 'anteprima', 'aria-label': 'Anteprima del PDF' },
    h('div', { class: 'comandi' }, bottone('Genera PDF', () => genera(), 'primario'), scelteLingua, comandoFoto), nota, rileggere, foglio);

  function comandi() {
    if (!lingue.includes(lingua)) lingua = lingue[0];
    scelteLingua.replaceChildren(...lingue.map(l =>
      casella(LINGUE[l], l === lingua, () => { lingua = l; comandi(); genera(); }, { gruppo: 'lingua-anteprima' })));
    comandoFoto.replaceChildren(casella('Foto', scelte.leggi('foto')?.[lingua], si => {
      scelte.scriviIn('foto', lingua, si); cambiato(); comandi(); genera();
    }), S.foto || !scelte.leggi('foto')?.[lingua] ? '' : scegliFoto('Carica la foto', () => { comandi(); genera(); }));
  }
  const mostra = el => pannello.lastElementChild.replaceWith(el);

  async function genera() {
    const mio = ++giro;
    pannello.classList.add('attesa');
    nota.textContent = 'Creo il PDF…';
    try {
      await Promise.all(traduzioni);
      if (lingua === 'en') await traduci(tuttiITesti());
      await salva();
      const versione = modifiche;
      const esito = await chiama('/api/pdf', { id: documento.id, lingua });
      if (mio !== giro) return;
      generata = versione;
      mostra(h('iframe', { title: 'Anteprima del CV', src: `${esito.url}?${Date.now()}#view=FitH&navpanes=0` }));
      nota.replaceChildren(
        esito.pagine > 2 ? h('strong', {}, `${esito.pagine} pagine: sono troppe, togli qualche voce. `) : esito.pagine === 1 ? '1 pagina. ' : `${esito.pagine} pagine. `,
        h('a', { href: esito.url, download: '' }, 'Scarica'), ` oppure aprilo da ${esito.file}`);
      const lista = esito.da_rivedere;
      rileggere.replaceChildren(lista.length ? h('details', { class: 'rileggere' },
        h('summary', {}, lista.length === 1 ? 'Una traduzione da rileggere' : `${lista.length} traduzioni da rileggere`),
        h('ul', {}, lista.map(r => h('li', {}, r.sezione === 'scelte' ? `${r.dove}: ` : h('a', { href: `#dati/${r.sezione === 'dati' ? '' : `${r.sezione}/${r.id}`}` }, r.dove),
          r.sezione === 'scelte' ? '' : ': ', h('span', { lang: 'en' }, r.en))))) : '');
    } catch (errore) {
      if (mio !== giro) return;
      nota.textContent = '';
      rileggere.replaceChildren();
      mostra(h('div', { class: 'foglio grave', role: 'alert' }, errore.message));
    } finally {
      if (mio === giro) pannello.classList.remove('attesa');
    }
  }
  const vecchia = () => { if (generata !== null && generata !== modifiche) nota.textContent = 'Hai fatto modifiche: premi "Genera PDF" per aggiornare.'; };
  document.addEventListener('cambiato', vecchia);
  staccaAnteprima = () => document.removeEventListener('cambiato', vecchia);
  comandi();
  if (generaSubito) { generaSubito = false; genera(); }
  return Object.assign(pannello, { aggiornaLingue(nuove) { lingue = nuove; comandi(); } });
}

function paginaCandidatura(id) {
  const c = trova(S.cv.candidature, id);
  if (!c) return paginaCandidature();
  const scelte = scelteDi(c, true);
  const foglio = anteprima(c, scelte, c.lingue);
  const titolo = h('h1', {}, nomeCandidatura(c));
  const aggiorna = chiave => v => { c[chiave] = v; titolo.textContent = nomeCandidatura(c); };
  return h('div', { class: 'con-anteprima' }, h('div', { class: 'colonna' },
    titolo,
    h('div', { class: 'campi' },
      campoSemplice('Azienda', c.azienda, aggiorna('azienda')), campoSemplice('Posizione', c.posizione, aggiorna('posizione')),
      h('label', { class: 'campo' }, 'Ambito', h('select', {
        value: c.ambito, onchange: e => { c.ambito = e.target.value; cambiato(); generaSubito = true; disegna(); },
      }, S.cv.ambiti.map(a => h('option', { value: a.id, selected: a.id === c.ambito }, a.nome)))),
      h('div', { class: 'campo' }, h('span', { class: 'etichetta' }, 'Lingua del CV'), h('div', { class: 'scelte' }, Object.entries(LINGUE).map(([l, nome]) =>
        casella(nome, c.lingue.includes(l), si => {
          const nuove = Object.keys(LINGUE).filter(x => (x === l ? si : c.lingue.includes(x)));
          if (!nuove.length) return disegna();
          c.lingue = nuove; cambiato(); foglio.aggiornaLingue(nuove);
        })))),
      campoSemplice('Link o note (restano solo qui)', c.note, aggiorna('note'), { righe: 1, largo: true })),
    h('p', { class: 'aiuto' }, 'Le modifiche qui sotto valgono solo per questa candidatura.'),
    editorScelte(scelte)), foglio);
}

// ---------------------------------------------------------------- Pagina: ambiti
function paginaAmbiti(id) {
  const ambito = trova(S.cv.ambiti, id) || S.cv.ambiti[0];
  const scelte = scelteDi(ambito, false);
  const usato = S.cv.candidature.filter(c => c.ambito === ambito.id).length;
  const titolo = h('h1', {}, ambito.nome);
  return h('div', { class: 'con-anteprima' }, h('div', { class: 'colonna' },
    h('div', { class: 'scelte' }, S.cv.ambiti.map(a => h('a', { class: 'bottone' + (a === ambito ? ' primario' : ''), href: `#ambiti/${a.id}`, 'aria-current': a === ambito && 'page' }, a.nome)),
      bottone('+ Nuovo ambito', () => {
        const nome = prompt(`Nome del nuovo ambito (parte dalle scelte di "${ambito.nome}"):`)?.trim();
        if (!nome) return;
        const nuovo = creaAmbito(nome, ambito);
        cambiato();
        location.hash = `ambiti/${nuovo.id}`;
      }, 'lieve')),
    h('div', { class: 'testata' }, titolo, bottone('Elimina ambito', () => {
      if (!confirm(`Eliminare l’ambito "${ambito.nome}"? Le tue esperienze restano in "I miei dati".`)) return;
      S.cv.ambiti = S.cv.ambiti.filter(a => a !== ambito);
      cambiato(); location.hash = 'ambiti'; disegna();
    }, 'lieve pericolo', { disabled: usato > 0 || S.cv.ambiti.length === 1, title: usato ? 'Lo usano alcune candidature' : '' })),
    campoSemplice('Nome dell’ambito', ambito.nome, v => { ambito.nome = v; titolo.textContent = v; }),
    usato ? h('p', { class: 'aiuto' }, `Le modifiche valgono anche per ${usato === 1 ? 'la candidatura' : `le ${usato} candidature`} di questo ambito.`) : '',
    editorScelte(scelte)), anteprima(ambito, scelte, Object.keys(LINGUE)));
}

// ---------------------------------------------------------------- Pagina: i miei dati
function paginaDati(sezione, aperta) {
  if (!S.schema.sezioni[sezione]?.tipo) sezione = '';
  const voceIndice = (chiave, titolo, quante) => h('a', { href: `#dati/${chiave}`, 'aria-current': chiave === sezione && 'page' }, titolo, quante ? h('span', {}, quante) : '');
  const indice = h('nav', { class: 'indice', 'aria-label': 'Sezioni del CV' }, voceIndice('', 'Contatti e foto'),
    Object.entries(S.schema.sezioni).filter(([, s]) => s.tipo).map(([k, s]) => voceIndice(k, s.titolo, S.cv.archivio[k]?.length)));
  return h('div', { class: 'con-indice' }, indice, sezione ? archivio(sezione, aperta) : contatti());
}

function contatti() {
  const d = S.cv.dati;
  return h('div', { class: 'colonna' }, h('h1', {}, 'Contatti e foto'),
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
  return h('div', { class: 'colonna' },
    h('div', { class: 'testata' }, h('h1', {}, titolo), bottone('Aggiungi voce', aggiungi, 'primario')),
    voci.length ? h('div', { class: 'elenco' }, voci.map(v => editorVoce(sezione, tipo, voci, v, v.id === aperta)))
      : h('p', {}, 'Nessuna voce: finché è vuota, la sezione non compare nel CV.'));
}

function editorVoce(sezione, tipo, voci, voce, aperta) {
  const riassunto = h('summary');
  const intitola = () => { const [a, b] = nomeVoce(voce); riassunto.replaceChildren(`${a} `, h('span', {}, b)); };
  const campi = S.schema.campi[tipo].map(([campo, etichetta, genere]) => {
    if (genere === 'punti') return editorPunti(voce);
    if (genere === 'casella') return h('div', { class: 'campo', style: 'align-content:end;padding-bottom:.5rem' }, casella(etichetta, voce[campo], si => { voce[campo] = si; intitola(); cambiato(); }));
    if (genere === 'semplice') return campoSemplice(etichetta, voce[campo], v => { voce[campo] = v; intitola(); }, { esempio: ['inizio', 'fine', 'data'].includes(campo) ? 'es. 09/2025' : '' });
    const lungo = ['testo', 'elenco'].includes(campo);
    return campoTradotto(etichetta, voce[campo] ||= {}, intitola, { righe: lungo ? 2 : 0, largo: lungo || campo === 'titolo', nome: genere === 'nome' });
  });
  const ambiti = h('div', { class: 'elenco' }, h('span', { class: 'etichetta' }, 'Compare in'), h('div', { class: 'scelte' }, S.cv.ambiti.map(a =>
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
  return h('details', { class: 'voce', id: `voce-${voce.id}`, open: !!aperta }, riassunto,
    h('div', { class: 'corpo' }, h('div', { class: 'campi' }, campi), ambiti, azioni));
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
const SCHEDE = { candidature: 'Candidature', dati: 'I miei dati', ambiti: 'Ambiti' };

function disegna(voceAperta) {
  const [pagina, primo, secondo] = location.hash.slice(1).split('/');
  const aperta = typeof voceAperta === 'string' ? voceAperta : secondo;
  staccaAnteprima();
  staccaAnteprima = () => {};
  const attuale = pagina === 'nuova' || !(pagina in SCHEDE) ? 'candidature' : pagina;
  $('schede').replaceChildren(...Object.entries(SCHEDE).map(([k, nome]) => h('a', { href: `#${k}`, 'aria-current': k === attuale && 'page' }, nome)));
  $('pagina').replaceChildren(
    pagina === 'nuova' ? paginaNuova() : pagina === 'dati' ? paginaDati(primo || '', aperta)
      : pagina === 'ambiti' ? paginaAmbiti(primo) : primo ? paginaCandidatura(primo) : paginaCandidature());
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
