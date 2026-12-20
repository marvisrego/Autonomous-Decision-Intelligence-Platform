import { BookOpen, UsersRound, TrendingUp, ArrowUpRight } from "lucide-react";

const starters = [
  [TrendingUp, "Revenue trends", "How did net revenue change in the last 90 days?"],
  [UsersRound, "Customer retention", "Which UAE customers are most at risk of inactivity?"],
  [BookOpen, "Business rules", "How do refunds and discounts affect net revenue?"],
] as const;

export function Starters({ onPick }: { onPick: (question: string) => void }) {
  return (
    <div className="starters" role="group" aria-label="Suggested questions">
      {starters.map(([Icon, title, prompt]) => (
        <button key={title} onClick={() => onPick(prompt)}>
          <span><Icon size={19} />{title}<ArrowUpRight size={16} /></span>
          {prompt}
        </button>
      ))}
    </div>
  );
}

// Nested, out-of-phase contours give the orb depth without a render loop.
const contours = Array.from({ length: 48 }, (_, i) => {
  const phase = i * Math.PI / 48;
  const points = Array.from({ length: 120 }, (_, j) => {
    const t = j * Math.PI / 60;
    const r = 48 + 11 * Math.sin(3 * t + phase * 2) + 4 * Math.cos(2 * t - phase * 4);
    const x = r * Math.cos(t);
    const y = r * Math.sin(t) * (0.67 + 0.3 * Math.cos(phase * 2));
    return [72 + x * Math.cos(phase) - y * Math.sin(phase),
            72 + x * Math.sin(phase) + y * Math.cos(phase)]
      .map(n => n.toFixed(1)).join(",");
  });
  return "M" + points.join("L") + "Z";
});

export function Welcome() {
  return (
    <section className="chat-welcome">
      <svg className="orb" viewBox="0 0 144 144" aria-hidden="true">
        <defs>
          <linearGradient id="silk" x2="1" y2="0.7">
            <stop stopColor="#71e4ff" />
            <stop offset=".42" stopColor="#889cff" />
            <stop offset=".76" stopColor="#bc92ff" />
            <stop offset="1" stopColor="#ffb6eb" />
          </linearGradient>
        </defs>
        <g fill="none" stroke="url(#silk)" strokeWidth=".85" strokeOpacity=".74">
          {contours.map((d, i) => <path key={i} d={d} />)}
        </g>
      </svg>
      <h1>What would you like to <em>explore?</em></h1>
      <p>Ask about revenue, customers, or business rules in NovaMart’s synthetic retail data.</p>
    </section>
  );
}
