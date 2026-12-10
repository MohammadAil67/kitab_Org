/* ==========================================================================
   Dishari · দিশারী — Alpine.js Client State (Book Bag, Wishlist, Reader, Language)
   ========================================================================== */

const BN_DIGITS = ['০', '১', '২', '৩', '৪', '৫', '৬', '৭', '৮', '৯'];

window.formatBDT = function (amount, lang = 'en') {
  const num = Math.max(0, Math.round(Number(amount) || 0)).toLocaleString('en-IN');
  if (lang === 'bn') {
    const bn = num.replace(/\d/g, (d) => BN_DIGITS[Number(d)]);
    return `৳${bn}`;
  }
  return `৳${num}`;
};

window.toBnDigits = function (val, lang = 'en') {
  const str = String(val ?? '');
  if (lang !== 'bn') return str;
  return str.replace(/\d/g, (d) => BN_DIGITS[Number(d)]);
};

function getCookie(name) {
  const match = document.cookie.match(new RegExp('(?:^|; )' + name + '=([^;]*)'));
  return match ? decodeURIComponent(match[1]) : null;
}

function setCookie(name, value, days = 365) {
  const d = new Date();
  d.setTime(d.getTime() + days * 24 * 60 * 60 * 1000);
  document.cookie = `${name}=${encodeURIComponent(value)}; expires=${d.toUTCString()}; path=/; SameSite=Lax`;
}

document.addEventListener('alpine:init', () => {
  const initialLang = getCookie('ak_lang') || 'en';
  let savedCart = [];
  let savedWish = [];
  try {
    savedCart = JSON.parse(localStorage.getItem('ak_cart_v1') || '[]');
    savedWish = JSON.parse(localStorage.getItem('ak_wishlist_v1') || '[]');
  } catch (e) {
    savedCart = [];
    savedWish = [];
  }

  Alpine.store('ak', {
    lang: initialLang,
    cart: Array.isArray(savedCart) ? savedCart : [],
    wishlist: Array.isArray(savedWish) ? savedWish : [],
    cartOpen: false,
    wishlistOpen: false,
    mobileMenuOpen: false,
    toast: { show: false, message: '', timer: null },

    // Interactive "Look Inside / একটু পড়ে দেখুন" modal reader state
    reader: {
      open: false,
      loading: false,
      book: null,
      pageIndex: 0,
      fontSize: 18,
      theme: 'cream', // cream | sepia | night
    },

    freeShippingThreshold: 1500,

    setLang(nextLang) {
      this.lang = nextLang === 'bn' ? 'bn' : 'en';
      setCookie('ak_lang', this.lang);
      document.documentElement.lang = this.lang;
    },

    t(en, bn) {
      return this.lang === 'bn' ? (bn || en) : (en || bn);
    },

    money(val) {
      return window.formatBDT(val, this.lang);
    },

    digits(val) {
      return window.toBnDigits(val, this.lang);
    },

    showToast(enMsg, bnMsg) {
      if (this.toast.timer) clearTimeout(this.toast.timer);
      this.toast.message = this.t(enMsg, bnMsg || enMsg);
      this.toast.show = true;
      this.toast.timer = setTimeout(() => {
        this.toast.show = false;
      }, 2800);
    },

    persistCart() {
      localStorage.setItem('ak_cart_v1', JSON.stringify(this.cart));
    },

    persistWishlist() {
      localStorage.setItem('ak_wishlist_v1', JSON.stringify(this.wishlist));
    },

    get cartCount() {
      return this.cart.reduce((sum, item) => sum + (item.qty || 1), 0);
    },

    get cartSubtotal() {
      return this.cart.reduce((sum, item) => sum + (item.price || 0) * (item.qty || 1), 0);
    },

    get freeShippingProgress() {
      return Math.min(100, Math.round((this.cartSubtotal / this.freeShippingThreshold) * 100));
    },

    get amountToFreeShipping() {
      return Math.max(0, this.freeShippingThreshold - this.cartSubtotal);
    },

    addToCart(book, openDrawer = true) {
      const existing = this.cart.find((item) => item.id === book.id);
      if (existing) {
        existing.qty = Math.min(25, (existing.qty || 1) + 1);
      } else {
        this.cart.push({
          id: book.id,
          slug: book.slug,
          title_en: book.title_en,
          title_bn: book.title_bn,
          author_en: book.author_en,
          author_bn: book.author_bn,
          price: Number(book.price),
          original_price: Number(book.original_price || book.price),
          cover_url: book.cover_url || '',
          bg_from: book.bg_from || '#64201A',
          bg_to: book.bg_to || '#3B110E',
          accent: book.accent || '#DFBC75',
          text: book.text || '#FAF4E8',
          qty: 1,
        });
      }
      this.persistCart();
      if (openDrawer) {
        this.cartOpen = true;
      } else {
        this.showToast(`Added "${book.title_en}" to your book bag`, `“${book.title_bn}” ব্যাগে যুক্ত হয়েছে`);
      }
    },

    updateQty(bookId, delta) {
      const item = this.cart.find((i) => i.id === bookId);
      if (!item) return;
      item.qty = (item.qty || 1) + delta;
      if (item.qty <= 0) {
        this.removeFromCart(bookId);
        return;
      }
      if (item.qty > 25) item.qty = 25;
      this.persistCart();
    },

    removeFromCart(bookId) {
      this.cart = this.cart.filter((i) => i.id !== bookId);
      this.persistCart();
    },

    clearCart() {
      this.cart = [];
      this.persistCart();
    },

    isWishlisted(bookId) {
      return this.wishlist.some((item) => item.id === bookId);
    },

    toggleWishlist(book) {
      if (this.isWishlisted(book.id)) {
        this.wishlist = this.wishlist.filter((i) => i.id !== book.id);
        this.persistWishlist();
        this.showToast('Removed from reading list', 'পছন্দের তালিকা থেকে সরানো হয়েছে');
      } else {
        this.wishlist.push({
          id: book.id,
          slug: book.slug,
          title_en: book.title_en,
          title_bn: book.title_bn,
          author_en: book.author_en,
          author_bn: book.author_bn,
          price: Number(book.price),
          original_price: Number(book.original_price || book.price),
          cover_url: book.cover_url || '',
          bg_from: book.bg_from || '#64201A',
          bg_to: book.bg_to || '#3B110E',
          accent: book.accent || '#DFBC75',
          text: book.text || '#FAF4E8',
        });
        this.persistWishlist();
        this.showToast('Saved to your reading list', 'পছন্দের তালিকায় সংরক্ষিত হয়েছে');
      }
    },

    async openReader(slug) {
      this.reader.open = true;
      this.reader.loading = true;
      this.reader.pageIndex = 0;
      this.reader.book = null;
      try {
        const res = await fetch(`/api/books/${encodeURIComponent(slug)}/sample`);
        if (res.ok) {
          this.reader.book = await res.json();
        }
      } catch (err) {
        console.error('Failed to load sample excerpt', err);
      } finally {
        this.reader.loading = false;
      }
    },

    closeReader() {
      this.reader.open = false;
    },

    nextPage() {
      if (!this.reader.book || !this.reader.book.sample_pages) return;
      if (this.reader.pageIndex < this.reader.book.sample_pages.length - 1) {
        this.reader.pageIndex++;
      }
    },

    prevPage() {
      if (this.reader.pageIndex > 0) {
        this.reader.pageIndex--;
      }
    },
  });
});

// Keyboard shortcuts for Look Inside reader
document.addEventListener('keydown', (e) => {
  if (!window.Alpine) return;
  const ak = Alpine.store('ak');
  if (!ak || !ak.reader.open) return;
  if (e.key === 'Escape') ak.closeReader();
  if (e.key === 'ArrowRight') ak.nextPage();
  if (e.key === 'ArrowLeft') ak.prevPage();
});
