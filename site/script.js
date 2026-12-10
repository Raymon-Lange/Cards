// ── Floating background cards in hero ──────────────────────────────────────
const suits = ['Hearts', 'Diamonds', 'Clubs', 'Spades'];
const ranks = ['Ace', '2', '3', '4', '5', '6', '7', '8', '9', '10', 'Jack', 'Queen', 'King'];

function randomCard() {
  const suit = suits[Math.floor(Math.random() * suits.length)];
  const rank = ranks[Math.floor(Math.random() * ranks.length)];
  return `../assets/${suit}/${suit}${rank}.png`;
}

function spawnBgCard(container) {
  const img = document.createElement('img');
  img.className = 'bg-card';
  img.src = randomCard();
  img.alt = '';

  const x = Math.random() * 100;
  const rot = (Math.random() - 0.5) * 60;
  const dur = 10 + Math.random() * 14;
  const delay = Math.random() * -dur;

  img.style.cssText = `
    left: ${x}%;
    --rot: ${rot}deg;
    animation-duration: ${dur}s;
    animation-delay: ${delay}s;
    width: ${40 + Math.random() * 40}px;
  `;

  container.appendChild(img);

  img.addEventListener('animationiteration', () => {
    img.style.left = `${Math.random() * 100}%`;
    img.src = randomCard();
  });
}

const bgContainer = document.getElementById('bgCards');
if (bgContainer) {
  for (let i = 0; i < 18; i++) spawnBgCard(bgContainer);
}

// ── Card fan showcase ───────────────────────────────────────────────────────
const fanCards = [
  { suit: 'Hearts',   rank: 'Ace'   },
  { suit: 'Spades',   rank: '7'     },
  { suit: 'Diamonds', rank: 'King'  },
  { suit: 'Clubs',    rank: 'Queen' },
  { suit: 'Hearts',   rank: '10'    },
  { suit: 'Spades',   rank: 'Jack'  },
  { suit: 'Diamonds', rank: '4'     },
  { suit: 'Clubs',    rank: 'Ace'   },
  { suit: 'Hearts',   rank: '3'     },
];

const fanContainer = document.getElementById('cardFan');
if (fanContainer) {
  const total = fanCards.length;
  fanCards.forEach(({ suit, rank }, i) => {
    const img = document.createElement('img');
    img.className = 'fan-card';
    img.src = `../assets/${suit}/${suit}${rank}.png`;
    img.alt = `${rank} of ${suit}`;

    // spread the cards in a fan arc
    const spread = 22;
    const angle = -((total - 1) / 2 - i) * spread;
    const translateY = Math.abs(angle) * 1.2;
    img.style.transform = `rotate(${angle}deg) translateY(${translateY}px)`;
    img.style.marginLeft = i === 0 ? '0' : '-24px';
    img.style.zIndex = i + 1;

    fanContainer.appendChild(img);
  });
}

// ── Intersection observer for fade-in animations ───────────────────────────
const observerOpts = { threshold: 0.12 };
const observer = new IntersectionObserver((entries) => {
  entries.forEach(entry => {
    if (entry.isIntersecting) {
      entry.target.classList.add('visible');
      observer.unobserve(entry.target);
    }
  });
}, observerOpts);

document.querySelectorAll(
  '.feature-card, .rule-step, .gallery-item, .arch-node'
).forEach(el => {
  el.style.opacity = '0';
  el.style.transform = (el.style.transform || '') + ' translateY(20px)';
  el.style.transition = 'opacity 0.5s ease, transform 0.5s ease';
  observer.observe(el);
});

// add .visible class via CSS
const style = document.createElement('style');
style.textContent = `.visible { opacity: 1 !important; transform: translateY(0) !important; }`;
document.head.appendChild(style);
