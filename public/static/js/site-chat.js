/* Flora, the guided chat assistant (site/_base.html; app/chatbot.py). Questions are buttons; the typing box shows
   only when she asks for something.
   - a listed question → her answer, then the list again
   - "Help me create an account" → prices? → business or personal → the details → "Yes, send it" (/chat/account)
   - "My question is not here" → question, name, email or phone → emailed to the team
   Tabs: Home, Messages, Help. Full screen on phones. Everything is set as text, never HTML. */
(function () {
  var root = document.querySelector('[data-chat]'); if (!root) return;
  var F = JSON.parse(root.querySelector('[data-flora]').textContent), W = F.words;
  var talking = F.lang;                     // the conversation's language: the one the visitor picks after hello
  var labels = F.menu_by_lang[talking] || F.menu.concat(F.more);
  function speak(lang) {                    // English or Français, picked: her words, list and questions follow
    if (!F.words_by_lang[lang]) return;
    talking = lang; W = F.words_by_lang[lang];
    labels = F.menu_by_lang[lang]; F.kinds = F.kinds_by_lang[lang]; F.accounts = F.accounts_by_lang[lang];
    if (typeof questionLists === 'function') questionLists();
  }
  var panel = root.querySelector('[data-chat-panel]'), log = root.querySelector('[data-chat-log]');
  var form = root.querySelector('[data-chat-form]'), input = form.querySelector('input'), opener = root.querySelector('[data-chat-open]');
  var csrf = (document.querySelector('meta[name=csrf-token]') || {}).content || '';
  var greeted = false, busy = false, waiting = null;          // waiting: what the typing box is for, or null
  var account = null;                                         // {kind, questions, at, details}

  // ---- what she shows ----
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function scroll() {                       // what was just asked at the top, its answer under it (never pushed out of sight)
    var mine = log.querySelectorAll('.cw-msg.me'), last = mine[mine.length - 1];
    log.scrollTop = last ? last.offsetTop - 12 : 0;
  }
  function say(who, text) { var b = el('div', 'cw-msg ' + who, text); log.appendChild(b); scroll(); return b; }
  function link(parent, href, label, outside) {
    var a = el('a', 'cw-msg-link', label); a.href = href; if (outside) { a.target = '_blank'; a.rel = 'noopener'; }
    parent.appendChild(a); return a;
  }
  function choices(list, row) {             // [[label, action]]: tappable answers; once one is tapped the others go
    var box = el('div', 'cw-choices' + (row ? ' cw-row' : ''));
    list.forEach(function (item) {
      var b = el('button', 'cw-choice' + (item[2] ? ' ' + item[2] : ''), item[0]); b.type = 'button';
      b.addEventListener('click', function () { if (busy) return; box.remove(); item[1](item[0]); });
      box.appendChild(b);
    });
    log.appendChild(box); scroll(); return box;
  }
  function typing(on, placeholder, type, ready, quiet) {  // the typing box: only while she waits for something typed
    form.hidden = !on; input.value = ready || ''; input.placeholder = placeholder || '';
    form.classList.toggle('cw-has-text', !!ready);
    input.readOnly = !!ready; form.classList.toggle('cw-ready', !!ready);   // ready: an answer written for them, only to send
    input.type = type === 'email' ? 'email' : type === 'phone' ? 'tel' : 'text';
    input.inputMode = type === 'code' ? 'numeric' : '';
    input.autocomplete = type === 'code' ? 'one-time-code' : 'off';
    // quiet: open, but no focus (a phone's keyboard doesn't jump up after every answer)
    if (on) { if (!quiet) setTimeout(function () { input.focus(); }, 30); } else waiting = null;
  }
  // ---- free typing, answered by the AI (F.ai: GEMINI_API_KEY is set on the server) ----
  var history = [];                         // the conversation so far, so "and for a year?" makes sense
  function freeTyping() {                   // under the buttons, always: "Ask me anything…"
    typing(true, W.ask_anything, 'text', '', true);
    waiting = { kind: F.ai ? 'ai' : 'other' };   // without the AI: passed to the team, with who asks
  }
  // "Help me create an account" asked in their own words (the server knows it too: chatbot.wants_account)
  function wantsAccount(text) {
    return /\b(cr[ea]{1,2}te?|crate|open|make|new|get|need|want|register|set ?up|sign ?up|cr[ée]er|ouvrir|avoir)\b.{0,30}\b(account|acount|accout|compte)s?\b|\b(account|compte)s?\b.{0,20}\b(create|creation|open|opening|cr[ée]er|ouvrir|cr[ée]ation)\b|\bsign ?up\b|\bs'inscrire\b/i.test(text);
  }
  // a name: letters only, one to five words — not "Hi", "No idea", a question or a sentence
  function looksLikeName(text) {
    var plain = text.toLowerCase().trim();
    if (/[?!@0-9]/.test(plain) || plain.split(/\s+/).length > 5) return false;
    var letters = plain.replace(/[^a-zà-ÿ]/g, '');
    if (letters.length < 2) return false;
    return !/^(hi|hello|hey|hii+|bonjour|salut|muraho|amakuru|yes|no|ok|okay|oui|non|thanks|thank you|merci|no idea|idk|nothing|none|test)$/.test(plain.replace(/[^a-zà-ÿ\s]/g, '').trim())
      && !/\b(help|create|crate|account|compte|price|prices|how|what|why|when|where|can|could|sure|please|question|want|need|is|are|do|does|my|your|you)\b/.test(plain);
  }
  function backButton() { choices([[W.back, function (t) { say('me', t); after(); }, 'quiet']]); }
  // a wrong name or contact: ask again once; the second time stop — nothing is sent, and they can go on
  function missed(again) {
    waiting.tries = (waiting.tries || 0) + 1;
    if (waiting.tries >= 2) { say('bot', W.not_sent); after(); return; }
    say('bot', again); input.value = ''; form.classList.remove('cw-has-text');
  }
  function aiAsk(question) {
    say('me', question); busy = true; typing(false);
    var wait = say('bot typing', W.typing);
    var before = history.slice(-8);
    history.push({ role: 'user', text: question });
    post(F.urls.ask, { question: question, ai: true, history: before, lang: talking })
      .then(function (r) {
        wait.remove(); busy = false;
        if (r.start_account) { history.pop(); startAccount(null); return; }   // "help me create an account"
        if (r.switch_lang) {                // "I only speak English": she goes on in that language, list and buttons too
          history.length = 0;
          speak(r.switch_lang);
          say('bot', r.answer); after();
          return;
        }
        var b = say('bot', r.answer || W.fail);
        if (r.link) link(b, r.link, r.link_label || r.link);
        if (r.ask_who) {                    // she doesn't know: who asks, and how to reach them → the team
          history.pop();
          say('bot', W.who_asks);
          typing(true, W.your_name); waiting = { kind: 'other_name', question: question, tries: 0 };
          backButton();
          return;
        }
        if (r.answer) history.push({ role: 'model', text: r.answer });
        after();
      })
      .catch(function (e) { wait.remove(); busy = false; history.pop(); say('bot', e === 'many' ? W.many : W.fail); after(); });
  }
  function post(url, body) {
    return fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json', 'Accept': 'application/json', 'X-CSRFToken': csrf },
                        body: JSON.stringify(body) })
      .then(function (r) { if (r.status === 429) throw 'many'; return r.json().then(function (j) { j._status = r.status; return j; }); });
  }

  // ---- the list of questions ----
  function menu(intro, all) {
    typing(false); account = null;
    if (intro) say('bot', intro);
    var list = [[W.create, startAccount, 'main']];
    F.menu.forEach(function (q, i) { list.push([labels[i] || q, function (t) { ask(q, t); }]); });
    if (all) F.more.forEach(function (q, i) { list.push([labels[F.menu.length + i] || q, function (t) { ask(q, t); }]); });
    else if (F.more.length) list.push([W.more, function () { say('me', W.more); menu(null, true); }, 'quiet']);
    list.push(F.ai ? [W.ask_ai, function (t) { say('me', t); say('bot', W.ask_ai_intro); freeTyping(); input.focus(); }, 'quiet']
                   : [W.other, otherQuestion, 'quiet']);
    choices(list);
    freeTyping();
  }
  function ask(question, shown) {           // shown: the question as written in the visitor's language
    say('me', shown || question); busy = true;
    var wait = say('bot typing', W.typing);
    post(F.urls.ask, { question: question, lang: talking })
      .then(function (r) {
        wait.remove(); var b = say('bot', r.answer || W.fail);
        if (r.link) link(b, r.link, r.link_label || r.link);
        if (r.passed_on) ways(b, r.reach || {}, question);
      })
      .catch(function (e) { wait.remove(); say('bot', e === 'many' ? W.many : W.fail); })
      .then(function () { busy = false; after(); });
  }
  function after() {                        // after an answer: two buttons, not the whole list again
    typing(false); account = null;
    choices([[W.create, startAccount, 'main'], [W.others, function (t) { say('me', t); menu(null); }, 'quiet']]);
    freeTyping();
  }
  function ways(bubble, reach) {             // our phone, WhatsApp and the Contact page (never our email address)
    var box = el('div', 'cw-msg-ways');
    if (reach.phone) link(box, 'tel:' + reach.phone.replace(/\s/g, ''), W.call + ': ' + reach.phone);
    if (reach.whatsapp) link(box, reach.whatsapp, W.whatsapp, true);
    if (reach.contact) link(box, reach.contact, W.contact);
    bubble.appendChild(box); scroll();
  }
  function otherQuestion(label) {
    say('me', label); say('bot', W.ask_other);
    waiting = { kind: 'other' }; typing(true, '…');
    choices([[W.back, function () { say('me', W.back); after(); }, 'quiet']]);
  }

  // ---- "Help me create an account" ----
  function startAccount(label) {             // label: the button tapped (null: they asked for it in their own words)
    typing(false);
    if (label) say('me', label);
    say('bot', W.pricing_seen);
    choices([[W.yes, function (t) { say('me', t); chooseKind(); }],
             [W.no, function (t) { say('me', t); var b = say('bot', W.see_prices); link(b, F.pricing, W.prices); menu(null); }]]);
  }
  function chooseKind() {
    say('bot', W.which_kind);
    choices(F.kinds.map(function (k) {
      return [k[1], function (t) { say('me', t); account = { kind: k[0], label: k[1], questions: F.accounts[k[0]], at: 0, details: {} }; next(); }];
    }));
  }
  function next() {                          // ask the next detail, or show them all back
    if (account.at >= account.questions.length) return review();
    var q = account.questions[account.at];
    var b = say('bot', q.ask); if (q.hint) b.appendChild(el('small', 'cw-hint', q.hint));
    var options = [];
    if (q.type === 'choice') options = q.choices.map(function (c) { return [c[1], function (t) { answer(q, c[0], t); }]; });
    if (q.type === 'currency') {
      options = q.choices.slice(0, 8).map(function (c) { return [c[0], function (t) { answer(q, c[0], t); }]; });
      options.push([W.another, function (t) { say('me', t); say('bot', W.type_currency); waiting = { kind: 'detail', q: q }; typing(true, 'RWF'); }, 'quiet']);
    }
    if (q.optional) options.push([W.skip, function (t) { answer(q, '', t); }, 'quiet']);
    if (q.type !== 'choice' && q.type !== 'currency') { waiting = { kind: 'detail', q: q }; typing(true, q.label, q.type); }
    if (options.length) choices(options);
  }
  function problem(q, value) {               // the same first checks as the server (it checks again)
    value = (value || '').trim();
    if (!value) return q.optional ? null : 'answer';
    if (q.type === 'email' && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(value)) return 'email';
    if (q.type === 'phone' && (value.replace(/\D/g, '').length < 7 || /[^\d\s+()\-.]/.test(value))) return 'phone';
    if (q.type === 'currency' && !q.choices.some(function (c) { return c[0] === value.toUpperCase(); })) return 'currency';
    return null;
  }
  function answer(q, value, shown) {
    say('me', shown || value || W.skip);
    account.details[q.key] = q.type === 'currency' ? (value || '').trim().toUpperCase() : (value || '').trim();
    typing(false); account.at += 1;
    var old = log.querySelector('.cw-choices'); if (old) old.remove();
    if (account.only) { account.only = false; review(); return; }   // only the email changed: everything shown again
    next();
  }
  function review() {
    typing(false);
    var b = say('bot', W.check), list = el('dl', 'cw-review');
    account.questions.forEach(function (q) {
      var v = account.details[q.key];
      if (q.type === 'choice') v = (q.choices.filter(function (c) { return c[0] === v; })[0] || [v, v])[1];
      list.appendChild(el('dt', '', q.label)); list.appendChild(el('dd', '', v || W.chosen_by_us));
    });
    b.appendChild(list); scroll();
    choices([[W.send_it, send, 'main'],
             [W.start_again, function (t) { say('me', t); say('bot', W.starting_again);
               account = { kind: account.kind, label: account.label, questions: account.questions, at: 0, details: {} }; chooseKindAgain(); }]]);
  }
  // ---- the emailed code: six boxes, the sixth sends; pasting fills all ----
  function askCode() {
    typing(false); waiting = null;
    var old = log.querySelector('.cw-code'); if (old) old.remove();
    var row = el('div', 'cw-code'); row.setAttribute('role', 'group'); row.setAttribute('aria-label', W.code_here);
    var boxes = [];
    for (var i = 0; i < 6; i++) {
      var b = document.createElement('input');
      b.type = 'text'; b.inputMode = 'numeric'; b.maxLength = 1; b.autocomplete = i ? 'off' : 'one-time-code';
      b.setAttribute('aria-label', W.code_here + ' ' + (i + 1));
      boxes.push(b); row.appendChild(b);
    }
    function fill(from, digits) {
      for (var k = 0; k < digits.length && from + k < 6; k++) boxes[from + k].value = digits[k];
      var next = boxes.findIndex(function (x) { return !x.value; });
      if (next < 0) { send(); return; }
      boxes[next].focus();
    }
    function send() {
      var code = boxes.map(function (x) { return x.value; }).join('');
      if (code.length !== 6 || busy) return;
      boxes.forEach(function (x) { x.disabled = true; });
      var left = log.querySelector('.cw-choices'); if (left) left.remove();
      busy = true; var wait = say('bot typing', W.checking);
      post(F.urls.code, { code: code })
        .then(function (r) { wait.remove(); busy = false; codeReply(r, row); })
        .catch(function (e) { wait.remove(); busy = false; say('bot', e === 'many' ? W.many : W.fail); askCode(); });
    }
    boxes.forEach(function (b, i) {
      b.addEventListener('input', function () {
        var digits = b.value.replace(/\D/g, '');
        b.value = '';
        if (digits) fill(i, digits);
      });
      b.addEventListener('keydown', function (e) {
        if (e.key === 'Backspace' && !b.value && i > 0) { boxes[i - 1].value = ''; boxes[i - 1].focus(); e.preventDefault(); }
        else if (e.key === 'ArrowLeft' && i > 0) boxes[i - 1].focus();
        else if (e.key === 'ArrowRight' && i < 5) boxes[i + 1].focus();
      });
      b.addEventListener('paste', function (e) {
        var text = ((e.clipboardData || window.clipboardData).getData('text') || '').replace(/\D/g, '');
        if (text) { e.preventDefault(); fill(i, text); }
      });
    });
    log.appendChild(row); scroll();
    choices([[W.resend, resend, 'quiet'], [W.change_email, changeEmail, 'quiet']]);
    setTimeout(function () { boxes[0].focus(); }, 60);
  }
  function codeReply(r, row) {
    if (r.ok) { row.remove(); say('bot', r.message); after(); return; }
    row.classList.add('cw-wrong');
    say('bot', r.problem || W.fail);
    if (r.restart) { row.remove(); after(); } else askCode();
  }
  function resend(label) {
    say('me', label); typing(false); busy = true; var wait = say('bot typing', W.sending);
    post(F.urls.resend, {})
      .then(function (r) { wait.remove(); busy = false; say('bot', r.message || r.problem || W.fail); if (r.restart) after(); else askCode(); })
      .catch(function (e) { wait.remove(); busy = false; say('bot', e === 'many' ? W.many : W.fail); askCode(); });
  }
  function changeEmail(label) {
    var code = log.querySelector('.cw-code'); if (code) code.remove();
    say('me', label); typing(false);
    var at = account.questions.findIndex(function (q) { return q.type === 'email'; });
    if (at < 0) { review(); return; }
    account.at = at; account.only = true; next();
  }
  function chooseKindAgain() { account = null; chooseKind(); }    // everything forgotten: from the first question
  function send(label) {
    say('me', label); busy = true; var wait = say('bot typing', W.sending);
    post(F.urls.account, { kind: account.kind, details: account.details })
      .then(function (r) {
        wait.remove();
        if (r.verify) { busy = false; say('bot', r.message); askCode(); return; }   // a code to their email first
        if (r.ok) { say('bot', r.message); busy = false; after(); return; }
        // the server found a problem: ask that detail again (and those after it keep their answers)
        var keys = Object.keys(r.problems || {});
        if (!keys.length) { say('bot', W.fail); busy = false; after(); return; }
        var at = account.questions.findIndex(function (q) { return q.key === keys[0]; });
        say('bot', r.problems[keys[0]]); busy = false;
        if (at < 0) { after(); return; }
        account.at = at; next();
      })
      .catch(function (e) { wait.remove(); busy = false; say('bot', e === 'many' ? W.many : W.fail); review(); });
  }

  // ---- the opening: hello, how are you, then the list ----
  function opening() {                       // hello in both languages; the visitor picks one
    say('bot', F.hello);
    choices(F.languages.map(function (l, i) {
      return [l[1], function (t) {
        say('me', t); speak(l[0]);
        say('bot', W.thanks_see);
        choices([[W.yes, function (t2) { say('me', t2); menu(W.here_list); }, 'main'],
                 [W.no, function (t2) { say('me', t2); goodbye(); }]]);
        freeTyping();
      }, i === 0 ? 'main' : ''];
    }), true);                              // side by side
    freeTyping();                           // or type straight away (in the page's language)
  }
  function goodbye() {                       // "No": thank them; the list stays one tap away if they change their mind
    say('bot', W.bye);
    choices([[W.see_help, function (t) { say('me', t); menu(W.here_list); }, 'quiet']]);
    freeTyping();
  }

  // ---- the typing box: the send button shows once something is typed ----
  input.addEventListener('input', function () { form.classList.toggle('cw-has-text', !!input.value.trim()); });
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var value = input.value.trim(); if (!value || busy || !waiting) return;
    if (waiting.kind === 'ai' || (waiting.kind === 'other' && F.ai)) {   // a question typed freely: the AI answers
      var left0 = log.querySelector('.cw-choices'); if (left0) left0.remove();
      if (wantsAccount(value)) { say('me', value); startAccount(null); return; }
      aiAsk(value); return;
    }
    // "My question is not here": the question, then who they are, then how to reach them — then it is sent
    if (waiting.kind === 'other') {
      var left1 = log.querySelector('.cw-choices'); if (left1) left1.remove();
      if (wantsAccount(value)) { say('me', value); startAccount(null); return; }
      say('me', value); say('bot', W.ask_other_who);
      typing(true, W.your_name); waiting = { kind: 'other_name', question: value, tries: 0 };
      backButton();
      return;
    }
    if (waiting.kind === 'other_name') {
      if (!looksLikeName(value)) { say('me', value); missed(W.bad_name); return; }
      var asked = waiting.question;
      say('me', value); say('bot', W.reach_you.replace('{name}', value.split(/\s+/)[0]));
      typing(true, W.email_or_phone); waiting = { kind: 'other_contact', question: asked, name: value, tries: 0 };
      backButton();
      return;
    }
    if (waiting.kind === 'other_contact') {
      var isEmail = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(value), digits = value.replace(/\D/g, '');
      var isPhone = !isEmail && digits.length >= 7 && digits.length <= 15 && !/[^\d\s+()\-.]/.test(value);
      if (!isEmail && !isPhone) { say('me', value); missed(W.bad_contact); return; }
      var sending = waiting; typing(false);
      var left = log.querySelector('.cw-choices'); if (left) left.remove();
      say('me', value); busy = true; var wait = say('bot typing', W.typing);
      post(F.urls.ask, { question: sending.question, name: sending.name, contact: value, pass_on: true, lang: talking })
        .then(function (r) { wait.remove(); var b = say('bot', r.answer || W.fail); if (r.reach) ways(b, r.reach); })
        .catch(function (err) { wait.remove(); say('bot', err === 'many' ? W.many : W.fail); })
        .then(function () { busy = false; after(); });
      return;
    }
    if (waiting.kind === 'code') {           // the 6 digits from the email
      var leftc = log.querySelector('.cw-choices'); if (leftc) leftc.remove();
      say('me', value); typing(false); busy = true; var waitc = say('bot typing', W.checking);
      post(F.urls.code, { code: value })
        .then(function (r) { waitc.remove(); busy = false; codeReply(r); })
        .catch(function (e) { waitc.remove(); busy = false; say('bot', e === 'many' ? W.many : W.fail); askCode(); });
      return;
    }
    var q = waiting.q, wrong = problem(q, value);
    if (wrong) {                             // say what is wrong, and keep asking the same thing
      say('me', value); say('bot', W['bad_' + wrong] || W.bad_answer);
      input.select(); return;
    }
    answer(q, value);
  });

  // ---- the tabs: Home, Messages, Help ----
  var tabs = root.querySelectorAll('[data-tab]');
  var homeSearch = root.querySelector('[data-home-search]'), helpSearch = root.querySelector('[data-help-search]');
  var homeList = root.querySelector('[data-home-questions]'), helpList = root.querySelector('[data-help-questions]');
  var helpNone = root.querySelector('[data-help-none]');
  // started: the conversation is open; skipHello: they came with something to ask (no language question first)
  function view(name, skipHello) {
    panel.dataset.view = name;
    tabs.forEach(function (t) { if (t.dataset.tab === name) t.setAttribute('aria-current', 'page'); else t.removeAttribute('aria-current'); });
    if (name === 'messages') {
      if (!greeted) { greeted = true; if (!skipHello) opening(); }
      scroll();
      if (!form.hidden && !skipHello && window.matchMedia('(hover: hover)').matches) setTimeout(function () { input.focus(); }, 50);
    }
    if (name === 'help') setTimeout(function () { helpSearch.focus(); }, 50);
  }
  function plain(text) { return (text || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, ''); }
  function allQuestions() {
    return F.menu.concat(F.more).map(function (q, i) { return { q: q, label: labels[i] || q }; });
  }
  function questionButton(item) {
    var b = el('button', 'cw-q'); b.type = 'button';
    b.appendChild(el('span', '', item.label));
    b.addEventListener('click', function () { askFromHelp(item); });
    return b;
  }
  function questionLists() {                // Home: the first four; Help: every one that matches the search
    homeList.textContent = '';
    allQuestions().slice(0, 4).forEach(function (item) { homeList.appendChild(questionButton(item)); });
    var words = plain(helpSearch.value).split(/\s+/).filter(Boolean), shown = 0;
    helpList.textContent = '';
    allQuestions().forEach(function (item) {
      var text = plain(item.label + ' ' + item.q);
      if (words.every(function (w) { return text.indexOf(w) >= 0; })) { helpList.appendChild(questionButton(item)); shown += 1; }
    });
    helpNone.hidden = shown > 0;
  }
  function clearChoices() { log.querySelectorAll('.cw-choices').forEach(function (c) { c.remove(); }); }
  function askFromHelp(item) {
    if (busy) { view('messages'); return; }
    view('messages', true); clearChoices(); typing(false);
    ask(item.q, item.label);
  }
  function askForAccount() {
    if (busy) { view('messages'); return; }
    var fresh = !greeted;
    view('messages', true); clearChoices();
    if (fresh) say('bot', W.hello_account);
    startAccount(W.create);
  }
  tabs.forEach(function (t) { t.addEventListener('click', function () { view(t.dataset.tab); }); });
  root.querySelectorAll('[data-go]').forEach(function (b) {
    b.addEventListener('click', function () { if (b.dataset.go === 'account') askForAccount(); else view('messages'); });
  });
  homeSearch.addEventListener('input', function () {      // typing in Home's search: carried over to Help
    helpSearch.value = homeSearch.value; homeSearch.value = ''; questionLists(); view('help');
  });
  helpSearch.addEventListener('input', questionLists);
  questionLists();

  // ---- open and close ----
  function show(open) {
    panel.hidden = !open; opener.setAttribute('aria-expanded', open ? 'true' : 'false'); root.classList.toggle('open', open);
    document.documentElement.classList.toggle('cw-chat-full', open);   // a phone: the page behind doesn't scroll
    if (open) view(panel.dataset.view || 'home');
  }
  opener.addEventListener('click', function () { show(panel.hidden); });
  // A button on the page that opens Flora ([data-open-assistant]); ="account" goes straight to asking for an account
  document.addEventListener('click', function (e) {
    var button = e.target.closest && e.target.closest('[data-open-assistant]');
    if (!button) return;
    show(true);
    if (button.dataset.openAssistant === 'account') askForAccount(); else view('messages');
  });
  root.querySelectorAll('[data-chat-close]').forEach(function (x) { x.addEventListener('click', function () { show(false); opener.focus(); }); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !panel.hidden) { show(false); opener.focus(); } });
  document.addEventListener('click', function (e) {          // a tap outside closes her (not a tap on an answer just taken away)
    if (!panel.hidden && e.target.isConnected && !root.contains(e.target) && !e.target.closest('[data-open-assistant]')) show(false);
  });
})();
