import React from 'react'

interface LogoProps {
  size?: 'sm' | 'md' | 'lg' | 'xl'
  variant?: 'icon' | 'full'
  className?: string
  showTagline?: boolean
  light?: boolean
}

export const Logo: React.FC<LogoProps> = ({
  size = 'md',
  variant = 'icon',
  className = '',
  showTagline = true,
  light = false,
}) => {
  // Dimension mappings
  const dimensions = {
    sm: { icon: 28, textClass: 'text-base', subClass: 'text-[9px]' },
    md: { icon: 38, textClass: 'text-xl', subClass: 'text-[11px]' },
    lg: { icon: 52, textClass: 'text-2xl', subClass: 'text-xs' },
    xl: { icon: 72, textClass: 'text-4xl', subClass: 'text-sm' },
  }[size]

  const dim = dimensions.icon

  // Voice Ledger SVG Icon (Option 1)
  const IconSvg = (
    <svg
      width={dim}
      height={dim}
      viewBox="0 0 100 100"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className="shrink-0 drop-shadow-sm select-none"
      aria-label="HisabVani Voice Ledger Logo"
    >
      <defs>
        {/* Deep Teal Gradient for the Speech Bubble */}
        <linearGradient id="bubbleGrad" x1="10" y1="5" x2="90" y2="95" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#0d9488" />
          <stop offset="50%" stopColor="#0f766e" />
          <stop offset="100%" stopColor="#115e59" />
        </linearGradient>

        {/* Vibrant Green Gradient for the Confirmed Checkmark */}
        <linearGradient id="checkGrad" x1="60" y1="50" x2="90" y2="80" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#4ade80" />
          <stop offset="100%" stopColor="#16a34a" />
        </linearGradient>

        {/* Warm Cream Ledger Page Gradient */}
        <linearGradient id="ledgerPage" x1="25" y1="30" x2="75" y2="70" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#ffffff" />
          <stop offset="100%" stopColor="#f4f5f4" />
        </linearGradient>

        {/* Drop shadow for the checkmark badge */}
        <filter id="badgeShadow" x="50" y="45" width="46" height="46" filterUnits="userSpaceOnUse">
          <feDropShadow dx="0" dy="2" stdDeviation="3" floodColor="#042f2e" floodOpacity="0.3" />
        </filter>
      </defs>

      {/* 1. Speech Bubble Background */}
      {/* Speech bubble path with subtle rounded tail pointing down-left */}
      <path
        d="M50 8C27.9086 8 10 24.5655 10 45C10 54.3414 13.7828 62.8398 20.043 69.2422C19.1 76.5 16.5 82.5 13.2 86.8C12.5 87.7 13.2 89 14.3 88.8C23.5 87.2 30.8 82.5 35.2 78.4C39.8 80.7 44.8 82 50 82C72.0914 82 90 65.4345 90 45C90 24.5655 72.0914 8 50 8Z"
        fill="url(#bubbleGrad)"
      />

      {/* Subtle Inner Highlight Border */}
      <path
        d="M50 10C29.0132 10 12 25.6695 12 45C12 53.8743 15.5925 61.9443 21.5371 68.0254C22.043 68.543 22.25 69.2773 22.0918 69.9805C21.4648 72.7812 20.3535 75.8281 18.8477 78.9395C24.4746 76.6211 29.6387 73.0645 33.3984 69.5781C33.8594 69.1504 34.4844 68.9668 35.1016 69.0762C39.8145 69.9102 44.8086 70.4 50 70.4"
        stroke="white"
        strokeOpacity="0.15"
        strokeWidth="1.5"
        strokeLinecap="round"
      />

      {/* 2. Open Ledger Book / Khata */}
      <g id="ledger-book">
        {/* Left Page */}
        <path
          d="M26 34C34 32.5 43 34 47.5 37.5V64C43 60.5 34 59 26 60.5V34Z"
          fill="url(#ledgerPage)"
        />
        {/* Right Page */}
        <path
          d="M74 34C66 32.5 57 34 52.5 37.5V64C57 60.5 66 59 74 60.5V34Z"
          fill="url(#ledgerPage)"
        />
        {/* Center Spine Crease */}
        <path
          d="M50 36V65"
          stroke="#0d9488"
          strokeWidth="2.5"
          strokeLinecap="round"
        />

        {/* Ledger Ruling Lines (Left Page - Debit / Udhaar) */}
        <line x1="30" y1="41" x2="44" y2="43" stroke="#0f766e" strokeOpacity="0.4" strokeWidth="1.5" strokeLinecap="round" />
        <line x1="30" y1="47" x2="44" y2="49" stroke="#0f766e" strokeOpacity="0.4" strokeWidth="1.5" strokeLinecap="round" />
        <line x1="30" y1="53" x2="42" y2="55" stroke="#0f766e" strokeOpacity="0.4" strokeWidth="1.5" strokeLinecap="round" />

        {/* Ledger Ruling Lines (Right Page - Credit / Jama) */}
        <line x1="56" y1="43" x2="70" y2="41" stroke="#0f766e" strokeOpacity="0.4" strokeWidth="1.5" strokeLinecap="round" />
        <line x1="56" y1="49" x2="68" y2="47" stroke="#0f766e" strokeOpacity="0.4" strokeWidth="1.5" strokeLinecap="round" />
        <line x1="56" y1="55" x2="65" y2="53" stroke="#0f766e" strokeOpacity="0.4" strokeWidth="1.5" strokeLinecap="round" />
      </g>

      {/* 3. Audio Voice Waves / Resonance Marks (Above Ledger) */}
      <g id="voice-waves" stroke="#5eead4" strokeWidth="2" strokeLinecap="round" opacity="0.9">
        <path d="M42 25C46 23.5 54 23.5 58 25" />
        <path d="M38 21C44 19 56 19 62 21" strokeOpacity="0.6" />
      </g>

      {/* 4. Confirmed Voice Entry Badge with Green Checkmark */}
      <g id="verified-badge" filter="url(#badgeShadow)">
        <circle cx="71" cy="65" r="16" fill="white" />
        <circle cx="71" cy="65" r="14" fill="url(#checkGrad)" />
        {/* Bold Checkmark */}
        <path
          d="M64 65L69 70L78 59"
          stroke="white"
          strokeWidth="3.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </g>
    </svg>
  )

  if (variant === 'icon') {
    return <div className={`inline-flex items-center justify-center ${className}`}>{IconSvg}</div>
  }

  return (
    <div className={`inline-flex items-center gap-3 select-none ${className}`}>
      {IconSvg}
      <div className="flex flex-col justify-center">
        <div className="flex items-baseline gap-1.5">
          <span
            className={`font-black tracking-tight leading-none ${dimensions.textClass} ${
              light ? 'text-white' : 'text-slate-900'
            }`}
          >
            Hisab<span className="text-teal-600 dark:text-teal-400">Vani</span>
          </span>
          <span className="rounded-md bg-teal-100 dark:bg-teal-900/40 px-1.5 py-0.5 text-[10px] font-bold text-teal-800 dark:text-teal-300">
            हिसाबवाणी
          </span>
        </div>
        {showTagline && (
          <p
            className={`font-medium tracking-tight mt-0.5 leading-none ${dimensions.subClass} ${
              light ? 'text-teal-200' : 'text-slate-500'
            }`}
          >
            Multilingual Voice Bookkeeping · बोलकर खाता चलाएं
          </p>
        )}
      </div>
    </div>
  )
}

export default Logo
