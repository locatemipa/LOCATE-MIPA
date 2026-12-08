// MIPO — pengaturan pesan dan interaksi, tanpa mengubah SVG.
(() => {
    const mipo = document.querySelector('.mipo-widget');
    if (!mipo) return;
    const tooltip = mipo.querySelector('.mipo-tooltip');
    const messages = [
        'Halo! Aku Mipo!',
        'Barang hilang? Yuk, cari!',
        'Menemukan barang? Yuk, laporkan!',
        'Barangmu sudah ketemu? Yeay!'
    ];
    let index = 0;
    let timer;

    // 01. Pesan muncul 3 detik, lalu tersembunyi 2 detik.
    function hideMessage() {
        mipo.classList.remove('is-open');
        mipo.setAttribute('aria-expanded', 'false');
        tooltip.setAttribute('aria-hidden', 'true');
        clearTimeout(timer);
        timer = setTimeout(showMessage, 2000);
    }

    function showMessage() {
        clearTimeout(timer);
        tooltip.textContent = messages[index];
        index = (index + 1) % messages.length;
        mipo.classList.add('is-open');
        mipo.setAttribute('aria-expanded', 'true');
        tooltip.setAttribute('aria-hidden', 'false');
        timer = setTimeout(hideMessage, 3000);
    }

    // 02. Klik, sentuhan, atau keyboard mengendalikan pesan.
    function toggleMessage() {
        if (mipo.classList.contains('is-open')) hideMessage();
        else showMessage();
    }
    mipo.addEventListener('click', toggleMessage);
    mipo.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            toggleMessage();
        }
        if (event.key === 'Escape') hideMessage();
    });
    document.addEventListener('click', (event) => {
        if (!mipo.contains(event.target) && mipo.classList.contains('is-open')) {
            hideMessage();
        }
    });
    hideMessage();
})();
