import React from 'react';

export default function SLTMobitelLogo({ className = "h-10 w-auto" }) {
  return (
    <svg
      viewBox="0 0 210 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-label="SLTMOBITEL"
    >
      {/* Top-left slanted bars */}
      {/* Dark Blue Bar */}
      <rect
        x="18"
        y="4"
        width="5.2"
        height="19"
        rx="2.6"
        transform="rotate(28 18 4)"
        fill="#004C97"
      />
      {/* Cyan / Light Blue Bar */}
      <rect
        x="29"
        y="6"
        width="5.2"
        height="21"
        rx="2.6"
        transform="rotate(28 29 6)"
        fill="#00AEEF"
      />
      {/* Lime Green Bar */}
      <rect
        x="23"
        y="17"
        width="5.2"
        height="19"
        rx="2.6"
        transform="rotate(28 23 17)"
        fill="#58B947"
      />
      {/* Small Navy Accent Bar */}
      <rect
        x="34"
        y="19"
        width="5.2"
        height="12"
        rx="2.6"
        transform="rotate(28 34 19)"
        fill="#003B73"
      />

      {/* SLTMOBITEL Wordmark */}
      <text
        x="34"
        y="53"
        fontFamily="'Inter', 'Segoe UI', Arial, sans-serif"
        fontWeight="800"
        fontSize="24"
        letterSpacing="0.5"
      >
        <tspan fill="#004C97">SLT</tspan>
        <tspan fill="#58B947">MOBITEL</tspan>
      </text>
    </svg>
  );
}