/** Decorative artwork stays local so the upload screen also works offline. */
export function DocumentArt() {
  return (
    <svg className="art" viewBox="0 0 236 134" aria-hidden="true">
      <defs>
        <linearGradient id="paper" x2=".2" y2="1">
          <stop stopColor="#fff" />
          <stop offset="1" stopColor="#f3fbff" />
        </linearGradient>
        <linearGradient id="beam" gradientUnits="userSpaceOnUse" x1="26" x2="210">
          <stop stopColor="#13caaa" stopOpacity="0" />
          <stop offset=".18" stopColor="#04bd9d" />
          <stop offset=".82" stopColor="#04bd9d" />
          <stop offset="1" stopColor="#13caaa" stopOpacity="0" />
        </linearGradient>
        <linearGradient id="light" x2="0" y2="1">
          <stop stopColor="#34f1c8" stopOpacity="0" />
          <stop offset="1" stopColor="#34f1c8" stopOpacity=".32" />
        </linearGradient>
        <filter id="lift" x="-50%" y="-40%" width="200%" height="200%">
          <feDropShadow dy="5" stdDeviation="5" floodColor="#155574" floodOpacity=".16" />
        </filter>
      </defs>
      <g filter="url(#lift)">
        <g transform="rotate(-15 90 70)">
          <rect x="55" y="30" width="66" height="83" rx="7" fill="#daebff" stroke="#8cb6f4" />
          <path d="M66 45h29M66 54h41M66 63h30" stroke="#85b0ed" strokeWidth="3.5" strokeLinecap="round" />
          <path d="M65 95V76h6v19zm10 0V70h6v25zm10 0V82h6v13z" fill="#6c9be8" />
        </g>
        <g transform="rotate(15 148 70)">
          <rect x="116" y="30" width="66" height="83" rx="7" fill="#ccf3e8" stroke="#62c6b2" />
          <circle cx="161" cy="49" r="9" fill="#5dcbb0" />
          <path d="M161 38v11h11" fill="#a9f0d9" stroke="#e4fff5" strokeWidth="1.5" />
          <path d="M129 70h39m-39 9h39m-29 9h29m-12 10h12" stroke="#65c2b0" strokeWidth="3.5" strokeLinecap="round" />
        </g>
        <path d="M86 12h48l23 23v72q0 7-7 7H86q-7 0-7-7V19q0-7 7-7Z" fill="url(#paper)" stroke="#97bcca" strokeWidth="1.25" />
        <path d="M134 12v16q0 7 7 7h16" fill="#dbeaf3" stroke="#97bcca" strokeWidth="1.15" />
        <path d="M93 31h21" stroke="#0b877b" strokeWidth="6" strokeLinecap="round" />
        <path d="M93 45h31m-31 9h49m-49 9h49m-49 9h29m11 0h9" stroke="#b3ccd6" strokeWidth="4" strokeLinecap="round" />
        <path d="M92 83h52" stroke="#d1e1e6" strokeWidth="1.5" />
        <path d="M93 95h14m16 0h19" stroke="#54b8aa" strokeWidth="4" strokeLinecap="round" />
      </g>
      <g className="scan-beam">
        <path d="M41 40h154v29H41z" fill="url(#light)" />
        <path d="M26 69h184" stroke="url(#beam)" strokeWidth="6" opacity=".19" />
        <path d="M26 69h184" stroke="url(#beam)" strokeWidth="2" />
      </g>
      <g fill="#2ab6a0">
        <path d="M38 23q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9M202 81q1 6 6 7-5 1-6 7-1-6-6-7 5-1 6-7" />
        <circle cx="193" cy="23" r="2.5" />
        <circle cx="36" cy="95" r="2" fill="#7ca4e6" />
      </g>
    </svg>
  )
}

export function SampleArt({ sample }: { sample: string }) {
  return (
    <svg className="sample-art" viewBox="0 0 48 56" aria-hidden="true">
      <rect x="4" y="6" width="36" height="46" rx="4" fill="currentColor" opacity=".15" transform="rotate(-8 22 29)" />
      <path d="M12 3h20l11 11v32q0 4-4 4H12q-4 0-4-4V7q0-4 4-4" fill="white" />
      <path d="M12 3h20l11 11v32q0 4-4 4H12q-4 0-4-4V7q0-4 4-4" fill="currentColor" fillOpacity=".07" stroke="currentColor" strokeOpacity=".42" />
      <path d="M32 3v8q0 3 3 3h8" fill="currentColor" opacity=".42" />
      <g stroke="currentColor" strokeLinecap="round" strokeWidth="2.5">
        <path d="M15 14h9" />
        {sample === 'statement' ? (
          <>
            <path d="M15 36v-6m5 6V25m5 11V20m5 16v-8m5 8V23" strokeWidth="3" />
            <path d="M15 42h21" opacity=".45" />
          </>
        ) : (
          <>
            <path d="M15 22h12m6 0h3M15 28h12m6 0h3M15 34h12m6 0h3" opacity=".58" />
            <path d={sample === 'binding' ? 'M15 41h12m6 0h3' : 'M26 41h10'} />
          </>
        )}
      </g>
      {sample === 'conflict' && <>
        <circle cx="37" cy="42" r="10" fill="currentColor" stroke="white" strokeWidth="2" />
        <path d="M37 37.5v5m0 3.5v.1" stroke="white" strokeLinecap="round" strokeWidth="2.3" />
      </>}
    </svg>
  )
}
