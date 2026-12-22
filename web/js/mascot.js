// Фирменный маскот «МозгоКот»: учёный кот в очках и академической шапочке.
let uid = 0;

export function catMark() {
  return `
<svg class="cat-mark" viewBox="0 0 64 64" aria-hidden="true">
  <defs>
    <linearGradient id="mk-bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#FFC15E"/><stop offset="1" stop-color="#FF7A3D"/>
    </linearGradient>
  </defs>
  <rect width="64" height="64" rx="19" fill="url(#mk-bg)"/>
  <path d="M14 31 11 13l14 8h14l14-8-3 18" fill="#241A52"/>
  <circle cx="32" cy="35" r="19" fill="#241A52"/>
  <path d="M15 35c0-4 2-8 5-10M49 35c0-4-2-8-5-10" stroke="#3B2E7E" stroke-width="3" stroke-linecap="round" fill="none"/>
  <circle cx="24.5" cy="34" r="7" fill="none" stroke="#FFD166" stroke-width="2.6"/>
  <circle cx="39.5" cy="34" r="7" fill="none" stroke="#FFD166" stroke-width="2.6"/>
  <path d="M31.5 34h1" stroke="#FFD166" stroke-width="2.6"/>
  <circle cx="25" cy="35" r="2.5" fill="#FFD166"/><circle cx="40" cy="35" r="2.5" fill="#FFD166"/>
  <path d="M29 42.5q3 2.8 6 0" stroke="#FFD166" stroke-width="2.4" stroke-linecap="round" fill="none"/>
</svg>`;
}

/** Полная иллюстрация кота. mood: happy | sad | neutral */
export function catArt(mood = 'happy') {
  const id = ++uid;
  const tail = `<path d="M168 184c25-2 36-16 30-34-4-12-17-13-22-5" fill="none" stroke="#F0933D" stroke-width="14" stroke-linecap="round"/>`;
  const body = `
    <path d="M62 132c-16 14-21 38-19 60 1 12 8 20 22 20h90c14 0 21-8 22-20 2-22-3-46-19-60Z" fill="#F7A04B"/>
    <ellipse cx="110" cy="186" rx="36" ry="26" fill="#FFE5C2"/>
    <ellipse cx="83" cy="205" rx="19" ry="10" fill="#FFE5C2"/>
    <ellipse cx="137" cy="205" rx="19" ry="10" fill="#FFE5C2"/>
    <path d="M75 204v6M83 204v7M91 204v6M129 204v6M137 204v7M145 204v6" stroke="#E7B783" stroke-width="2.4" stroke-linecap="round"/>
  `;
  const eyes =
    mood === 'sad'
      ? `<path d="M44 62q11-7 22-3M116 62q-11-7-22-3" stroke="#2A1E55" stroke-width="4" fill="none" stroke-linecap="round"/>
         <circle cx="58" cy="91" r="10.5" fill="#fff"/><circle cx="56" cy="94" r="6.2" fill="#241A4F"/><circle cx="54" cy="91.5" r="2.2" fill="#fff"/>
         <circle cx="102" cy="91" r="10.5" fill="#fff"/><circle cx="100" cy="94" r="6.2" fill="#241A4F"/><circle cx="98" cy="91.5" r="2.2" fill="#fff"/>
         <path d="M112 108q4 8 0 13" stroke="#7FD8FF" stroke-width="3.5" stroke-linecap="round" fill="none"/>`
      : `<circle cx="58" cy="89" r="11.5" fill="#fff"/><circle cx="60" cy="91" r="6.8" fill="#241A4F"/><circle cx="58" cy="88.5" r="2.4" fill="#fff"/>
         <circle cx="102" cy="89" r="11.5" fill="#fff"/><circle cx="104" cy="91" r="6.8" fill="#241A4F"/><circle cx="102" cy="88.5" r="2.4" fill="#fff"/>`;
  const mouth =
    mood === 'sad'
      ? `<path d="M80 116q-8-7-15 1M80 116q8-7 15 1" stroke="#4A2B3A" stroke-width="3.2" fill="none" stroke-linecap="round"/>`
      : mood === 'neutral'
        ? `<path d="M80 114q-7 5-13 1M80 114q7 5 13 1" stroke="#4A2B3A" stroke-width="3.2" fill="none" stroke-linecap="round"/>`
        : `<path d="M80 113q-9 9-17 2M80 113q9 9 17 2" stroke="#4A2B3A" stroke-width="3.2" fill="none" stroke-linecap="round"/>`;
  const face = `
    <g transform="translate(30 14)">
      <path d="M28 62 22 18q0-8 8-4l34 24Z" fill="#FFB25C"/>
      <path d="M132 62 138 18q0-8-8-4l-34 24Z" fill="#FFB25C"/>
      <path d="M32 48 30 26l20 14Z" fill="#FF8FA3"/>
      <path d="M128 48 130 26l-20 14Z" fill="#FF8FA3"/>
      <path d="M80 32c40 0 62 26 62 56 0 32-26 50-62 50S18 120 18 88c0-30 22-56 62-56Z" fill="#FFB25C"/>
      <path d="M72 37q8 13 8 24M80 35v26M88 37q-8 13-8 24" stroke="#E8842E" stroke-width="5" stroke-linecap="round" fill="none"/>
      <ellipse cx="80" cy="112" rx="36" ry="24" fill="#FFE5C2"/>
      <circle cx="38" cy="112" r="7" fill="#FF8FA3" opacity=".45"/><circle cx="122" cy="112" r="7" fill="#FF8FA3" opacity=".45"/>
      <path d="M10 101 31 105M12 115 33 112M150 101 129 105M148 115 127 112" stroke="#4A2B3A" stroke-width="2.4" stroke-linecap="round" opacity=".5"/>
      ${eyes}
      <path d="M73 105q7-5 14 0-3 7-7 8-4-1-7-8Z" fill="#FF7A8A"/>
      ${mouth}
      <circle cx="57" cy="88" r="22" fill="rgba(150,230,255,.12)" stroke="#2A1E55" stroke-width="4.5"/>
      <circle cx="103" cy="88" r="22" fill="rgba(150,230,255,.12)" stroke="#2A1E55" stroke-width="4.5"/>
      <path d="M79 86q1-5 2 0M35 85l-11-5M125 85l11-5" stroke="#2A1E55" stroke-width="4.5" stroke-linecap="round" fill="none"/>
      <path d="M80 7 142 29 80 49 18 29Z" fill="#2D2468"/>
      <path d="M80 7 142 29 80 49 18 29Z" fill="none" stroke="#3F338F" stroke-width="2"/>
      <rect x="55" y="38" width="50" height="12" rx="4" fill="#221A52"/>
      <path d="M138 29q10 8 8 24" stroke="#FFD166" stroke-width="4" stroke-linecap="round" fill="none"/>
      <circle cx="146" cy="57" r="5" fill="#FFD166"/>
    </g>
  `;
  return `
<svg class="cat-art cat-art--${mood}" viewBox="0 0 220 220" role="img" aria-label="Кот-учёный МозгоКот">
  <defs>
    <linearGradient id="cat-body-${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFB25C"/><stop offset="1" stop-color="#F0933D"/></linearGradient>
  </defs>
  ${tail}
  <g fill="url(#cat-body-${id})">${body}</g>
  ${face}
</svg>`;
}
