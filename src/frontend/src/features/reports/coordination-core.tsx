import "./coordination.css";

// The artwork is decorative. All destinations remain native, focusable links.
export function CoordinationCore() {
  return (
    <svg className="ops-core" viewBox="0 0 960 340" aria-hidden="true">
      <defs>
        <linearGradient id="ops-metal">
          <stop stopColor="#0d182e" />
          <stop offset=".14" stopColor="#47659b" />
          <stop offset=".27" stopColor="#15223e" />
          <stop offset=".52" stopColor="#5471a1" />
          <stop offset=".63" stopColor="#182340" />
          <stop offset=".96" stopColor="#080e21" />
          <stop offset="1" stopColor="#466797" />
        </linearGradient>
        <linearGradient id="ops-glass" x2=".8" y2="1">
          <stop stopColor="#b1fcff" />
          <stop offset=".35" stopColor="#297cac" />
          <stop offset=".65" stopColor="#31467c" />
          <stop offset="1" stopColor="#9deeff" />
        </linearGradient>
        <radialGradient id="ops-light">
          <stop stopColor="#c4ffff" />
          <stop offset=".2" stopColor="#38faff" stopOpacity=".8" />
          <stop offset="1" stopColor="#008dff" stopOpacity="0" />
        </radialGradient>
        <pattern
          id="ops-grid"
          width="72"
          height="36"
          patternUnits="userSpaceOnUse"
        >
          <path
            d="M0 18 36 0 72 18 36 36Z"
            fill="none"
            stroke="#66adff"
            strokeOpacity=".12"
          />
          <circle cx="36" r="1.4" fill="#66adff" opacity=".45" />
        </pattern>
      </defs>
      <rect width="960" height="340" fill="url(#ops-grid)" />
      <g transform="translate(480 199)">
        <ellipse rx="290" ry="142" fill="url(#ops-light)" opacity=".26" />
        {[155, 176, 223, 289].map((r, i) => (
          <ellipse
            key={r}
            rx={r}
            ry={r * 0.45}
            fill="none"
            stroke="#68c9ff"
            opacity=".42"
            strokeDasharray={i % 2 ? "2 8" : "56 6 2 6"}
          />
        ))}
        {["#49f4c7", "#5cd8ff", "#c29bff", "#ffaf71"].map((color, i) => {
          const x = i % 2 ? 1 : -1,
            y = i < 2 ? -1 : 1;
          return (
            <g
              key={color}
              transform={`scale(${x} ${y})`}
              fill="none"
              stroke={color}
            >
              <path
                d="M78 31 166 75H223L320 124"
                opacity=".12"
                strokeWidth="8"
              />
              <path
                d="M78 31 166 75H223L320 124"
                opacity=".72"
                strokeWidth="1.6"
              />
              <path
                className="ops-signal"
                d="M78 31 166 75H223L320 124"
                strokeDasharray="12 300"
                strokeLinecap="round"
                strokeWidth="3"
              />
              <circle cx="166" cy="75" r="4" fill="#07142b" strokeWidth="2" />
            </g>
          );
        })}
        {[20, 11, 0].map((y, i) => (
          <g key={y} transform={`translate(0 ${y})`}>
            <path
              d="M-124 0a124 53 0 1 0 248 0v9a124 53 0 1 1-248 0Z"
              fill="url(#ops-metal)"
              stroke="#426a93"
            />
            <ellipse
              rx="124"
              ry="53"
              fill="#0d1e39"
              stroke={i === 1 ? "#44faff" : "#3c6487"}
              strokeWidth="2"
            />
          </g>
        ))}
        <ellipse
          rx="114"
          ry="48"
          stroke="#65d9ff"
          strokeWidth="4"
          strokeDasharray="1 6"
          fill="none"
        />
        <ellipse
          rx="96"
          ry="41"
          stroke="#57f6ff"
          fill="url(#ops-light)"
          strokeWidth="2"
        />
        <g className="ops-stack">
          {[0, -32, -64].map((y, i) => (
            <g key={y} transform={`translate(0 ${y - 12})`}>
              <path
                d="M-68 -21 0 10 68 -21V0L0 32 -68 0Z"
                fill="url(#ops-metal)"
                stroke="#699bc9"
              />
              <path
                d="M-68 -4 0 27 68 -4"
                stroke="#5df8ff"
                strokeWidth="2"
                fill="none"
              />
              <path
                d="M-68 -21 0 -52 68 -21 0 11Z"
                stroke="#9aefff"
                fill="url(#ops-glass)"
              />
              <path
                d="M-55 -21 0 -46 55 -21 0 4Z"
                stroke="#5eefff"
                fill="#112a54"
              />
              {Array.from({ length: 11 }, (_, j) => (
                <path
                  key={j}
                  d={`M${10 + j * 5} ${12 - j * 2.35}v6`}
                  stroke={j % 4 === i ? "#7beaff" : "#030d20"}
                  strokeWidth="2"
                />
              ))}
              {[0, 1, 2].map((j) => (
                <circle
                  key={j}
                  cx={-55 + j * 7}
                  cy={-6 + j * 3.2}
                  r="2"
                  fill={j === 0 ? "#53ffbc" : "#8ccfff"}
                />
              ))}
            </g>
          ))}
          <ellipse
            cy="-97"
            rx="80"
            ry="52"
            fill="url(#ops-light)"
            opacity=".68"
          />
          <path
            d="M-24 -99 0 -110 24 -99 0 -87Z"
            fill="#e8ffff"
            stroke="#75ffff"
            strokeWidth="3"
          />
        </g>
      </g>
    </svg>
  );
}
