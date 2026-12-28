// Phone page of « Correction assistée »: photos of one student's copy -> the computer, then the next student.
// Also the page where a student hands in their own work (kind « travail »): photos or files -> their copy.
(function () {
  'use strict'
  var base = location.pathname.replace(/\/+$/, '')
  var pages = []          // {blob, url}
  var sent = []
  var busy = false
  var work = null         // a student's own work: {formats, accept, depot, open…}
  var noun = 'la copie'
  var $ = function (id) { return document.getElementById(id) }

  function toast(text, err) {
    var t = $('toast')
    t.textContent = text
    t.className = 'toast' + (err ? ' err' : '')
    t.style.display = 'block'
    clearTimeout(toast.timer)
    toast.timer = setTimeout(function () { t.style.display = 'none' }, err ? 5000 : 2200)
  }

  function render() {
    var g = $('grid')
    g.innerHTML = ''
    pages.forEach(function (p, i) {
      var d = document.createElement('div')
      d.className = 'thumb'
      var img = document.createElement('img')
      img.src = p.url
      img.alt = 'Page ' + (i + 1)
      var n = document.createElement('span')
      n.textContent = 'p. ' + (i + 1)
      var x = document.createElement('button')
      x.type = 'button'
      x.setAttribute('aria-label', 'Retirer la page ' + (i + 1))
      x.textContent = '×'
      x.onclick = function () { URL.revokeObjectURL(p.url); pages.splice(i, 1); render() }
      d.appendChild(img); d.appendChild(n); d.appendChild(x)
      g.appendChild(d)
    })
    $('empty').style.display = pages.length ? 'none' : 'block'
    var s = $('send')
    s.disabled = busy || !pages.length
    s.textContent = busy ? 'Envoi…' : pages.length ? verb() + ' (' + pages.length + ' page' + (pages.length > 1 ? 's' : '') + ')' : verb()
    $('shoot').textContent = pages.length ? '📷 Page suivante' : '📷 Photo'
    renderCam()
  }

  function verb() { return (work ? 'Déposer ' : 'Envoyer ') + noun }
  function plural(n) { return n + ' page' + (n > 1 ? 's' : '') }

  // ---- In-page camera (HTTPS only): the viewfinder stays open, one tap per page, send from there. ----
  var stream = null, track = null, shooting = false
  var liveCam = !!(window.isSecureContext && navigator.mediaDevices && navigator.mediaDevices.getUserMedia)

  function renderCam() {
    var n = pages.length, name = $('name').value.trim()
    $('camWho').textContent = (name ? name + ' · ' : '') + 'Page ' + (n + 1)
    $('camLbl').textContent = n ? 'Page suivante' : 'Photo'
    $('camCount').textContent = n + ' p.'
    var t = $('camThumb')
    if (n) {
      if (t.tagName !== 'IMG') { var img = document.createElement('img'); img.id = 'camThumb'; t.parentNode.replaceChild(img, t); t = img }
      t.src = pages[n - 1].url; t.alt = 'Page ' + n
    } else if (t.tagName === 'IMG') {
      var ph = document.createElement('span'); ph.className = 'ph'; ph.id = 'camThumb'; t.parentNode.replaceChild(ph, t)
    }
    $('camSend').disabled = busy || !n
    $('camSend').textContent = busy ? 'Envoi…' : work ? 'Déposer ➜' : 'Envoyer ➜'
    $('camShoot').disabled = shooting || busy
    $('camShoot').classList.toggle('busy', shooting)
  }

  function openCamera() {
    var constraints = { audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 3840 }, height: { ideal: 2160 } } }
    navigator.mediaDevices.getUserMedia(constraints).then(function (s) {
      stream = s
      track = s.getVideoTracks()[0]
      var v = $('video')
      v.srcObject = s
      v.play().catch(function () {})
      $('camview').classList.add('open')
      document.body.style.overflow = 'hidden'
      renderCam()
    }).catch(function () {
      // Permission refused or no camera: fall back to the phone's camera app.
      liveCam = false
      $('cam').click()
    })
  }

  function closeCamera() {
    if (stream) stream.getTracks().forEach(function (t) { t.stop() })
    stream = track = null
    $('video').srcObject = null
    $('camview').classList.remove('open')
    document.body.style.overflow = ''
  }

  function frameBlob() {
    var v = $('video')
    return new Promise(function (resolve, reject) {
      var w = v.videoWidth, h = v.videoHeight
      if (!w || !h) return reject(new Error('Caméra pas encore prête'))
      var k = Math.min(1, 2200 / Math.max(w, h))
      var c = document.createElement('canvas')
      c.width = Math.round(w * k); c.height = Math.round(h * k)
      c.getContext('2d').drawImage(v, 0, 0, c.width, c.height)
      c.toBlob(function (b) { b ? resolve(b) : reject(new Error('Photo impossible')) }, 'image/jpeg', 0.85)
    })
  }

  function snap() {
    if (shooting || busy || !track) return
    shooting = true; renderCam()
    var f = $('flash'); f.classList.add('on'); setTimeout(function () { f.classList.remove('on') }, 60)
    if (navigator.vibrate) navigator.vibrate(30)
    // Full-resolution still when the browser offers it (Chrome on Android), else the video frame.
    var still = window.ImageCapture
      ? new window.ImageCapture(track).takePhoto().then(shrink).catch(frameBlob)
      : frameBlob()
    still.then(function (b) { pages.push({ blob: b, url: URL.createObjectURL(b) }); render() })
      .catch(function (e) { toast(e.message || 'Photo impossible', true) })
      .then(function () { shooting = false; renderCam() })
  }

  // ---- Phone's own camera app (plain HTTP): after each photo, a sheet offers the next page in one tap. ----
  function openSheet() {
    var n = pages.length
    if (!n) return
    $('sheetImg').src = pages[n - 1].url
    $('sheetTitle').textContent = 'Page ' + n + ' ajoutée'
    $('sheetSub').textContent = plural(n) + (work ? ' pour ce travail.' : ' pour cette copie.')
    $('sheetSend').textContent = verb() + ' (' + plural(n) + ')'
    $('sheet').classList.add('open')
  }
  function closeSheet() { $('sheet').classList.remove('open') }

  function renderSent() {
    var ul = $('sent')
    ul.innerHTML = ''
    if (!sent.length) { ul.innerHTML = '<li class="sub">Aucune pour l\'instant.</li>'; return }
    sent.slice().reverse().forEach(function (c) {
      var li = document.createElement('li')
      var a = document.createElement('span'); a.textContent = c.name
      var b = document.createElement('span'); b.className = 'sub'; b.textContent = c.pages ? c.pages + ' p.' : ''
      li.appendChild(a); li.appendChild(b); ul.appendChild(li)
    })
  }

  // Scale a photo down on the phone: faster upload, same reading quality.
  function shrink(file) {
    return new Promise(function (resolve) {
      var url = URL.createObjectURL(file)
      var img = new Image()
      img.onload = function () {
        var max = 2200, w = img.naturalWidth, h = img.naturalHeight, k = Math.min(1, max / Math.max(w, h))
        var c = document.createElement('canvas')
        c.width = Math.round(w * k); c.height = Math.round(h * k)
        c.getContext('2d').drawImage(img, 0, 0, c.width, c.height)
        URL.revokeObjectURL(url)
        c.toBlob(function (b) { resolve(b || file) }, 'image/jpeg', 0.85)
      }
      img.onerror = function () { URL.revokeObjectURL(url); resolve(file) }
      img.src = url
    })
  }

  function addFiles(list) {
    var files = Array.prototype.slice.call(list || [])
    if (!files.length) return Promise.resolve(false)
    return Promise.all(files.map(shrink)).then(function (blobs) {
      blobs.forEach(function (b) { pages.push({ blob: b, url: URL.createObjectURL(b) }) })
      render()
      return true
    })
  }

  // ---- A student's own work: what is in, what is missing. ----
  function join(a) { return a.length < 2 ? a.join('') : a.slice(0, -1).join(', ') + ' et ' + a[a.length - 1] }
  function renderWork() {
    var d = work.depot, lack = d ? d.missing : []
    noun = d ? 'ces pages' : 'mon travail'
    $('name').style.display = $('nameLabel').style.display = 'none'
    $('meta').textContent = work.student + (work.formats.length ? ' · à déposer : ' + join(work.formats) : '')
    $('empty').textContent = d ? 'Vous pouvez ajouter des pages ou un fichier.' : 'Photographiez chaque page de votre travail, dans l\'ordre.'
    $('hint').textContent = 'Posez la feuille à plat, bien éclairée, toute la page dans le cadre. Vos photos deviennent un seul PDF.'
    $('sentLabel').textContent = d ? 'Travail déposé ✓' : 'Pas encore déposé'
    $('doc').style.display = work.open ? 'flex' : 'none'
    $('docs').accept = work.accept.join(',')
    $('shoot').disabled = $('pick').disabled = !work.open
    $('missing').style.display = lack.length || !work.open ? 'block' : 'none'
    $('missing').textContent = !work.open ? work.reason : '⚠️ Il manque le fichier ' + join(lack) + '. Ajoutez-le ici ou à partir de votre ordinateur.'
    sent = d ? d.files.slice().reverse() : []
    renderSent()
    if (!d) $('sent').innerHTML = '<li class="sub">Rien n\'est remis tant que vous n\'avez pas appuyé sur « Déposer ».</li>'
    if (/[?&]ici=1/.test(location.search)) $('back').style.display = 'flex'
    render()
  }

  function post(fd) {
    return fetch(base + '/copy', { method: 'POST', body: fd }).then(function (r) {
      if (r.status === 413) throw new Error('Envoi trop gros (25 Mo au plus) : envoyez moins de pages ou de fichiers à la fois')
      return r.json().then(function (d) { return { ok: r.ok, d: d } })
    }).then(function (res) {
      if (!res.ok) throw new Error(res.d && res.d.detail || 'Envoi impossible')
      return res
    })
  }

  function clearPages() { pages.forEach(function (p) { URL.revokeObjectURL(p.url) }); pages = [] }

  function received(res) {
    work = res.d.work
    var lack = work.depot ? work.depot.missing : []
    toast(lack.length ? 'Déposé, mais il manque : ' + join(lack) : 'Travail déposé ✓', lack.length > 0)
    renderWork()
  }

  function sendDocs(list) {
    var files = Array.prototype.slice.call(list || [])
    if (!files.length || busy) return
    busy = true; render()
    var fd = new FormData()
    files.forEach(function (f) { fd.append('photos', f, f.name) })
    post(fd).then(received).catch(function (e) { toast(e.message || 'Envoi impossible', true) }).then(function () { busy = false; render() })
  }

  function send() {
    if (!pages.length || busy) return
    busy = true; render()
    var fd = new FormData()
    fd.append('name', $('name').value)
    pages.forEach(function (p, i) { fd.append('photos', p.blob, 'page' + (i + 1) + '.jpg') })
    post(fd)
      .then(function (res) {
        if (work) { clearPages(); closeSheet(); closeCamera(); received(res); return }
        sent.push({ name: res.d.copy.name || res.d.copy.file, pages: res.d.copy.pages })
        clearPages()
        $('name').value = ''
        $('meta').textContent = res.d.n_copies + ' copie' + (res.d.n_copies > 1 ? 's' : '') + ' envoyée' + (res.d.n_copies > 1 ? 's' : '')
        renderSent()
        toast('Copie envoyée ✓ Étudiant suivant')
        closeSheet()
        if (!stream) window.scrollTo({ top: 0, behavior: 'smooth' })
      })
      .catch(function (e) { toast(e.message || 'Envoi impossible', true) })
      .then(function () { busy = false; render() })
  }

  $('shoot').onclick = function () { liveCam ? openCamera() : $('cam').click() }
  $('pick').onclick = function () { $('gal').click() }
  $('cam').onchange = function (e) { addFiles(e.target.files).then(function (added) { if (added) openSheet() }); e.target.value = '' }
  $('sheetNext').onclick = function () { closeSheet(); $('cam').click() }
  $('sheetSend').onclick = send
  $('sheetDone').onclick = closeSheet
  $('camShoot').onclick = snap
  $('camSend').onclick = send
  $('camClose').onclick = closeCamera
  $('camDone').onclick = closeCamera
  $('name').oninput = renderCam
  document.addEventListener('visibilitychange', function () { if (document.hidden && stream) closeCamera() })
  $('gal').onchange = function (e) { addFiles(e.target.files); e.target.value = '' }
  $('send').onclick = send
  $('doc').onclick = function () { $('docs').click() }
  $('docs').onchange = function (e) { sendDocs(e.target.files); e.target.value = '' }

  fetch(base + '/info').then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d } }) }).then(function (res) {
    if (!res.ok) throw new Error(res.d && res.d.detail || 'Lien expiré')
    $('title').textContent = res.d.title
    if (res.d.kind === 'travail') {
      work = res.d.work
      document.title = 'CourseGen · ' + res.d.title
      renderWork()
      return
    }
    var n = res.d.n_copies
    $('meta').textContent = (res.d.kind === 'lab' ? 'Rapports de laboratoire · ' : 'Examen · ') + n + ' copie' + (n > 1 ? 's' : '') + ' envoyée' + (n > 1 ? 's' : '')
    sent = (res.d.names || []).map(function (x) { return { name: x } })
    renderSent()
  }).catch(function (e) {
    $('meta').textContent = e.message
    $('shoot').disabled = $('pick').disabled = true
  })
  render()
})()
