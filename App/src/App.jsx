import { useState, useEffect, createContext, useContext } from "react";
import { useRecommendations, useTopCards, useSimulation, DEFAULT_USER } from "./useRecommendations.js";
import { plotUrl } from "./api.js";
import ProfileForm from "./ProfileForm.jsx";
import TrendChart from "./TrendChart.jsx";
import { UserCtx, useUser } from "./UserContext.jsx";
import ModelPicker from "./ModelPicker.jsx";
import { formatBonus, clearRecommendationCache } from "./useRecommendations.js";

const fontMain = "'Satoshi', 'SF Pro Display', sans-serif";
const fontMono = "'JetBrains Mono', monospace";

// ============ THEMES ============
const themes = {
  dark: {
    bg: "#0c0c14", card: "#16161f", cardBorder: "rgba(255,255,255,0.08)",
    surface: "#1c1c28", text: "#f5f5fa", textSec: "#b0b0c4", textTer: "#7a7a96",
    accent: "#6ee7b7", accentDim: "rgba(110,231,183,0.14)", accentGlow: "rgba(110,231,183,0.25)",
    gold: "#fbbf24", red: "#f87171", blue: "#60a5fa", purple: "#a78bfa", pink: "#f472b6", orange: "#fb923c",
    navBg: "#0c0c14", inputBg: "#1c1c28", shimmer: "rgba(255,255,255,0.1)", shimmerSub: "rgba(255,255,255,0.06)",
    gradAccent: "linear-gradient(135deg, #6ee7b7, #34d399)", barTrack: "rgba(255,255,255,0.08)",
    outerBg: "#060609", phoneShadow: "0 0 0 1px rgba(255,255,255,0.1), 0 40px 80px rgba(0,0,0,0.8)",
    notch: "rgba(255,255,255,0.2)", chatUser: "linear-gradient(135deg, #6ee7b7, #34d399)", chatUserText: "#0c0c14",
    pieBg: "#0c0c14", sliceDim: 0.25, sliceNorm: 0.75,
    treeLine: "rgba(255,255,255,0.12)", treeNode: "#6ee7b7", treeNodeDim: "#7a7a96",
  },
  light: {
    bg: "#f8f7f4", card: "#ffffff", cardBorder: "rgba(0,0,0,0.07)",
    surface: "#f0efec", text: "#1a1a2e", textSec: "#4a4a62", textTer: "#8888a0",
    accent: "#0f766e", accentDim: "rgba(15,118,110,0.08)", accentGlow: "rgba(15,118,110,0.12)",
    gold: "#b45309", red: "#dc2626", blue: "#2563eb", purple: "#7c3aed", pink: "#db2777", orange: "#ea580c",
    navBg: "#ffffff", inputBg: "#f0efec", shimmer: "rgba(0,0,0,0.05)", shimmerSub: "rgba(0,0,0,0.03)",
    gradAccent: "linear-gradient(135deg, #0f766e, #0d9488)", barTrack: "rgba(0,0,0,0.07)",
    outerBg: "#e8e6e1", phoneShadow: "0 0 0 1px rgba(0,0,0,0.08), 0 40px 80px rgba(0,0,0,0.15)",
    notch: "rgba(0,0,0,0.2)", chatUser: "linear-gradient(135deg, #0f766e, #0d9488)", chatUserText: "#ffffff",
    pieBg: "#f8f7f4", sliceDim: 0.3, sliceNorm: 0.85,
    treeLine: "rgba(0,0,0,0.1)", treeNode: "#0f766e", treeNodeDim: "#8888a0",
  },
};

const ThemeCtx = createContext(themes.light);
const useTheme = () => useContext(ThemeCtx);

// ============ DATA ============
const cats = [
  { cat: "Rent", amount: "$990", icon: "\u{1F3E0}", dColor: "#6ee7b7", lColor: "#0f766e", card: "Bilt Mastercard", reason: "Only card earning points on rent. No fee." },
  { cat: "Groceries", amount: "$290", icon: "\u{1F6D2}", dColor: "#60a5fa", lColor: "#2563eb", card: "Chase Sapphire Preferred", reason: "Min spend priority -- $1,600 left for 75K bonus" },
  { cat: "Dining", amount: "$200", icon: "\u{1F37D}\u{FE0F}", dColor: "#a78bfa", lColor: "#7c3aed", card: "Chase Sapphire Preferred", reason: "Min spend + 3x dining multiplier" },
  { cat: "Gas", amount: "$110", icon: "\u{26FD}", dColor: "#f472b6", lColor: "#db2777", card: "Chase Sapphire Preferred", reason: "Route to CSP for min spend" },
  { cat: "Travel", amount: "$90", icon: "\u{2708}\u{FE0F}", dColor: "#fb923c", lColor: "#ea580c", card: "Chase Sapphire Preferred", reason: "5x via Chase travel portal" },
  { cat: "Other", amount: "$120", icon: "\u{1F4E6}", dColor: "#9494ae", lColor: "#64748b", card: "Chase Sapphire Preferred", reason: "Default to CSP for min spend" },
];

const allCards = [
  { name: "Chase Sapphire Preferred", short: "CSP", color: "#1e3a5f", fee: "$95/yr", network: "Visa", bonusStatus: "In progress", bonusDetail: "$2,400 / $4,000 -- 18 days left", points: { bal: "12,400", cur: "UR", val: "$186" }, intro: "Premium travel card. 3x dining, 2x travel. 75K welcome bonus (~$940). Transfer 1:1 to Hyatt, United.", perks: ["3x dining, 2x travel", "1:1 transfers to Hyatt/United", "$50 annual hotel credit", "Primary car rental insurance"], benefits: null },
  { name: "Chase Freedom Flex", short: "CFF", color: "#1a4980", fee: "$0", network: "MC", bonusStatus: "Completed", bonusDetail: "20K UR -- Oct 2025", points: { bal: "8,240", cur: "UR", val: "$82" }, intro: "No-fee card with 5% rotating categories, 3% dining. Pairs with Sapphire for boosted redemptions.", perks: ["5% rotating categories", "3% dining + drugstores", "No annual fee"], benefits: null },
  { name: "Discover it", short: "Discover", color: "#7c3a00", fee: "$0", network: "Disc", bonusStatus: "Completed", bonusDetail: "Cashback match Jun 2025", points: { bal: "$147", cur: "Cash", val: "$147" }, intro: "No-fee card. 5% rotating categories. First-year cashback match doubles all rewards.", perks: ["5% rotating categories", "Cashback match (year 1)", "No annual fee"], benefits: null },
  { name: "Bilt Mastercard", short: "Bilt", color: "#2a2a3e", fee: "$0", network: "MC", bonusStatus: "Active", bonusDetail: "3/5 transactions this month", points: { bal: "22,680", cur: "Bilt", val: "$340" }, intro: "Only card earning points on rent. Transfer 1:1 to Hyatt, AA, United. Requires 5 transactions/month.", perks: ["1x rent (unique)", "3x dining, 2x travel", "1:1 transfers"], benefits: null },
];

const premiumEx = { name: "Amex Platinum", short: "Plat", color: "#3d3d4a", fee: "$695/yr", network: "Amex", bonusStatus: "Completed", bonusDetail: "150K MR -- Mar 2025", points: { bal: "94,200", cur: "MR", val: "$1,884" }, intro: "Ultra-premium travel card. Centurion lounge access, 5x flights, extensive annual credits.", perks: ["5x flights (Amex Travel)", "Centurion Lounge", "Global Entry credit", "Annual credits"], benefits: [{ name: "Airline", total: 200, used: 200, icon: "\u{2708}\u{FE0F}" }, { name: "Hotel", total: 200, used: 120, icon: "\u{1F3E8}" }, { name: "Uber", total: 200, used: 150, icon: "\u{1F697}" }, { name: "Entertainment", total: 240, used: 160, icon: "\u{1F3AC}" }, { name: "Walmart+", total: 155, used: 155, icon: "\u{1F6CD}\u{FE0F}" }, { name: "Saks", total: 100, used: 50, icon: "\u{1F454}" }] };

const recs = [
  { rank: 1, name: "Chase Sapphire Preferred", bonus: "75,000 pts", bonusVal: "~$940", fee: "$95/yr", spend: "$4K / 3mo", fit: 94, reasoning: "2/24 safe. 75K near all-time high. Dining + travel match your pattern.", urgency: "May drop mid-March", plan: ["Route non-rent spend -> CSP (~$810/mo)", "Months 1-2: ~$1,620 organic", "Month 3: prepay taxes via Plastiq", "Done: Hittable in ~2.5 months"] },
  { rank: 2, name: "Amex Gold Card", bonus: "90,000 pts", bonusVal: "~$1,620", fee: "$250/yr", spend: "$6K / 6mo", fit: 78, reasoning: "4x groceries + dining. Fee offset by $240 in credits. Doesn't count toward 5/24.", urgency: "Stable -- apply after CSP", plan: ["Apply ~June after CSP posts", "6-month window generous", "Normal spend covers it"] },
];

// ============ TIMELINE SIMULATOR DATA ============
const simMonths = ["Mar '26", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan '27", "Feb", "Mar '27"];

const simSnapshots = [
  { month: 0, label: "Mar '26", status: "2/24", cards: 4, offers: 12, events: ["CSP bonus deadline (18d)", "Bilt rent day (5d)"] },
  { month: 1, label: "Apr", status: "2/24", cards: 4, offers: 12, events: ["Tax season -- route to CSP", "CSP bonus should post"] },
  { month: 2, label: "May", status: "2/24", cards: 4, offers: 11, events: ["CSP bonus confirmed", "Citi Premier 75K available"] },
  { month: 3, label: "Jun", status: "2/24", cards: 4, offers: 10, events: ["Apply for Amex Gold? (best window)", "Citi 75K offer ends 6/30"] },
  { month: 4, label: "Jul", status: "3/24", cards: 5, offers: 10, events: ["Amex Gold min spend begins", "CSP first AF still 11mo away"] },
  { month: 5, label: "Aug", status: "3/24", cards: 5, offers: 10, events: ["Amex Gold spend in progress", "Summer travel -- use CSP 5x"] },
  { month: 6, label: "Sep", status: "3/24", cards: 5, offers: 9, events: ["Amex Gold bonus should post", "Consider Citi/CapOne next?"] },
  { month: 7, label: "Oct", status: "3/24", cards: 5, offers: 9, events: ["3 Chase slots still open", "Venture X 75K stable"] },
  { month: 8, label: "Nov", status: "3/24", cards: 5, offers: 9, events: ["Holiday spend -- maximize categories", "Apply for CapOne Venture X?"] },
  { month: 9, label: "Dec", status: "3/24 or 4/24", cards: 5, offers: 8, events: ["Venture X min spend window", "Year-end review"] },
  { month: 10, label: "Jan '27", status: "3-4/24", cards: 5, offers: 8, events: ["CSP annual fee approaching", "Call for retention offer"] },
  { month: 11, label: "Feb", status: "3-4/24", cards: 5, offers: 8, events: ["CSP retention decision", "Downgrade to CFF if no offer"] },
  { month: 12, label: "Mar '27", status: "2-3/24", cards: 5, offers: 8, events: ["CFF opened date falls off 5/24", "New Chase slot opens!"] },
];

// Decision tree: what if you pick card A vs B at each timepoint
const decisionTree = {
  label: "Today (2/24)", children: [
    {
      label: "Apply CSP now", ev: "$940", month: 0, valid: true, best: true,
      children: [
        {
          label: "Amex Gold (Jun)", ev: "+$1,370", month: 3, valid: true, best: true,
          children: [
            { label: "Venture X (Nov)", ev: "+$1,125", month: 8, valid: true, best: true, children: [], cumEv: "$3,435" },
            { label: "Citi Premier (Nov)", ev: "+$750", month: 8, valid: true, best: false, children: [], cumEv: "$3,060" },
          ],
          cumEv: "$2,310"
        },
        {
          label: "Citi Premier (Jun)", ev: "+$750", month: 3, valid: true, best: false,
          children: [
            { label: "Amex Gold (Oct)", ev: "+$1,370", month: 7, valid: true, best: false, children: [], cumEv: "$3,060" },
          ],
          cumEv: "$1,690"
        },
      ],
      cumEv: "$940"
    },
    {
      label: "Apply Amex Gold now", ev: "$1,370", month: 0, valid: true, best: false,
      children: [
        {
          label: "CSP (Jun)", ev: "+$940", month: 3, valid: true, best: false,
          children: [
            { label: "Venture X (Nov)", ev: "+$1,125", month: 8, valid: true, best: false, children: [], cumEv: "$3,435" },
          ],
          cumEv: "$2,310"
        },
      ],
      cumEv: "$1,370"
    },
    {
      label: "Apply Citi Premier now", ev: "$750", month: 0, valid: true, best: false,
      children: [
        {
          label: "CSP (Apr)", ev: "+$940", month: 1, valid: true, best: false,
          children: [],
          cumEv: "$1,690"
        },
      ],
      cumEv: "$750"
    },
  ]
};

// Time-sensitive actions
const urgentActions = [
  { action: "Apply for CSP before 75K offer drops", days: 21, type: "urgent", value: "$940" },
  { action: "Citi Strata Premier 75K ends 6/30", days: 98, type: "soon", value: "$750" },
  { action: "CSP min spend: $1,600 remaining", days: 18, type: "urgent", value: "$940" },
];

// Cancellation reminders
const cancelReminders = [
  { date: "Apr 15, 2026", title: "CSP Annual Fee", desc: "Call retention. Downgrade to CFF if no offer. Save $95.", type: "fee", card: "Chase Sapphire Preferred", action: "Call -> Retention offer -> Downgrade to Freedom Flex", savings: "$95", urgency: "upcoming", days: 22 },
  { date: "Mar 8", title: "CSP Min Spend Deadline", desc: "$1,600 remaining to earn $940 bonus", type: "bonus", card: "Chase Sapphire Preferred", action: "Route all non-rent spend to CSP. Prepay taxes if needed.", savings: "$940", urgency: "urgent", days: 13 },
  { date: "Jul 2026", title: "Amex Blue Cash AF", desc: "Bonus earned. Groceries covered elsewhere. $95 not justified.", type: "cancel", card: "Amex Blue Cash", action: "Call retention -> Downgrade to Blue Cash Everyday ($0)", savings: "$95", urgency: "upcoming", days: 120 },
  { date: "Feb 24", title: "Bilt Rent Day", desc: "Need 5 transactions before rent payment", type: "action", card: "Bilt Mastercard", action: "Make 5 small purchases (coffee, etc.) before paying rent.", savings: "990 pts", urgency: "soon", days: 5 },
  { date: "Jun 30", title: "Citi Premier Offer Expires", desc: "75K TYP offer ends -- apply before or lose out", type: "offer", card: "Citi Strata Premier", action: "Apply after CSP bonus posts (~May/June)", savings: "$750", urgency: "soon", days: 98 },
  { date: "Mar 2027", title: "CFF falls off 5/24", desc: "Chase Freedom Flex opened date exits 24-month window", type: "info", card: "Chase Freedom Flex", action: "New Chase slot opens. Plan next Chase card.", savings: "1 slot", urgency: "future", days: 371 },
];

const chatR = {
  "Best path for next 12mo?": "CSP now ($940) -> Amex Gold June ($1,370) -> Venture X Nov ($1,125). Total EV: $3,435 in first-year value across 3 cards.",
  "When to cancel CSP?": "Not yet! Earn the bonus first ($940). In Jan 2027, call for retention offer. If nothing good, downgrade to Freedom Flex ($0 AF) to keep UR points.",
  "Amex Gold worth $250?": "Yes, but wait until June. 4x grocery+dining = ~$375/yr. Fee offset by $240 credits. Apply after CSP bonus posts.",
  "Citi Premier or Venture X?": "Venture X is better long-term: $300 travel credit + 10K anniversary miles = effectively $0 AF. But Citi 75K expires 6/30 -- apply Citi first if you want both.",
};

const quickM = [
  { name: "Costco", icon: "\u{1F3EA}", card: "Chase Sapphire Preferred", reason: "Min spend priority -- $1,600 left" },
  { name: "Lyft", icon: "\u{1F697}", card: "Chase Sapphire Preferred", reason: "Min spend. Bilt = 1x here." },
  { name: "Amazon", icon: "\u{1F4E6}", card: "Discover it", reason: "5% Q1 rotating category" },
  { name: "Starbucks", icon: "\u{2615}", card: "Chase Sapphire Preferred", reason: "Min spend + 3x dining" },
];

// ============ GLASS CARD ============
function Glass({ children, style, onClick, glow }) {
  const T = useTheme();
  return (
    <div onClick={onClick} style={{
      background: T.card, borderRadius: 16, border: `1px solid ${T.cardBorder}`,
      position: "relative", overflow: "hidden",
      boxShadow: glow ? `0 0 30px ${T.accentGlow}` : "none",
      ...(onClick ? { cursor: "pointer" } : {}), ...style
    }}>
      <div style={{ position: "absolute", top: 0, left: 0, right: 0, height: 1, background: `linear-gradient(90deg, transparent, ${T.shimmer}, transparent)` }}/>
      {children}
    </div>
  );
}

// ============ PIE CHART ============
function PieChart({ selected, onSelect, isDark }) {
  const T = useTheme();
  const size = 250, cx = 125, cy = 125, oR = 110, iR = 70;
  const n = cats.length, sa = 360 / n, tr = a => (a * Math.PI) / 180;
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} style={{ display: "block", margin: "0 auto" }}>
      {isDark && <defs><filter id="glow"><feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>}
      {cats.map((c, i) => {
        const a1 = i * sa - 90, a2 = (i + 1) * sa - 90, isSel = selected === i;
        const r = oR + (isSel ? 6 : 0);
        const color = isDark ? c.dColor : c.lColor;
        const path = `M ${cx+r*Math.cos(tr(a1))} ${cy+r*Math.sin(tr(a1))} A ${r} ${r} 0 0 1 ${cx+r*Math.cos(tr(a2))} ${cy+r*Math.sin(tr(a2))} L ${cx+iR*Math.cos(tr(a2))} ${cy+iR*Math.sin(tr(a2))} A ${iR} ${iR} 0 0 0 ${cx+iR*Math.cos(tr(a1))} ${cy+iR*Math.sin(tr(a1))} Z`;
        const mid = (a1 + a2) / 2, lR = (oR + iR) / 2;
        const lx = cx + lR * Math.cos(tr(mid)), ly = cy + lR * Math.sin(tr(mid));
        return (
          <g key={i} onClick={() => onSelect(i)} style={{ cursor: "pointer" }} filter={isSel && isDark ? "url(#glow)" : undefined}>
            <path d={path} fill={color} opacity={selected !== null && !isSel ? T.sliceDim : isSel ? 1 : T.sliceNorm} stroke={T.pieBg} strokeWidth="2.5" style={{ transition: "all 0.25s" }}/>
            <text x={lx} y={ly - 7} textAnchor="middle" dominantBaseline="central" fontSize="18" style={{ pointerEvents: "none" }}>{c.icon}</text>
            <text x={lx} y={ly + 12} textAnchor="middle" dominantBaseline="central" fontSize="10" fill="#fff" fontFamily={fontMain} fontWeight="700" letterSpacing="0.03em" style={{ pointerEvents: "none", textTransform: "uppercase" }}>{c.cat}</text>
          </g>
        );
      })}
      <circle cx={cx} cy={cy} r={iR - 3} fill={T.pieBg}/>
      <circle cx={cx} cy={cy} r={iR - 3} fill="none" stroke={T.shimmerSub} strokeWidth="1"/>
      {selected !== null ? (() => { const s = cats[selected]; return (
        <>
          <text x={cx} y={cy - 18} textAnchor="middle" fontSize="11" fill={T.textTer} fontFamily={fontMono} fontWeight="500" letterSpacing="0.12em">USE</text>
          <text x={cx} y={cy + 3} textAnchor="middle" fontSize="14" fill={T.text} fontFamily={fontMain} fontWeight="700">{s.card.includes("Sapphire") ? "Sapphire Pref" : s.card.includes("Bilt") ? "Bilt" : s.card.includes("Discover") ? "Discover" : s.card}</text>
          <text x={cx} y={cy + 21} textAnchor="middle" fontSize="12" fill={T.accent} fontFamily={fontMono} fontWeight="600">{s.amount}/mo</text>
        </>
      ); })() : (
        <>
          <text x={cx} y={cy - 4} textAnchor="middle" fontSize="12" fill={T.textTer} fontFamily={fontMain} fontWeight="500">Tap a category</text>
          <text x={cx} y={cy + 14} textAnchor="middle" fontSize="11" fill={T.textTer} fontFamily={fontMono}>&uarr;</text>
        </>
      )}
    </svg>
  );
}

// ============ CARD DETAIL ============
function CardDetail({ card, onClose }) {
  const T = useTheme();
  const feeN = parseInt(card.fee.replace(/\D/g, "")) || 0;
  const usedT = card.benefits ? card.benefits.reduce((s, b) => s + b.used, 0) : 0;
  return (
    <div style={{ position: "absolute", inset: 0, background: T.bg, zIndex: 100, display: "flex", flexDirection: "column", borderRadius: 40, overflow: "hidden" }}>
      <div style={{ background: `linear-gradient(135deg, ${card.color}, ${card.color}dd)`, padding: "54px 20px 20px", position: "relative" }}>
        <div style={{ position: "absolute", inset: 0, background: "linear-gradient(180deg, transparent 50%, rgba(0,0,0,0.3))" }}/>
        <div onClick={onClose} style={{ cursor: "pointer", position: "relative", color: "rgba(255,255,255,0.85)", fontSize: 15, fontFamily: fontMain, fontWeight: 500, marginBottom: 12 }}>&larr; Back</div>
        <div style={{ position: "relative" }}>
          <div style={{ fontSize: 20, fontWeight: 700, color: "#fff", fontFamily: fontMain, letterSpacing: "-0.02em" }}>{card.name}</div>
          <div style={{ display: "flex", gap: 20, marginTop: 12 }}>
            {[["Fee", card.fee], ["Network", card.network], ["Status", card.bonusStatus]].map(([l, v], j) => (
              <div key={j}><div style={{ fontSize: 11, color: "rgba(255,255,255,0.6)", fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em" }}>{l}</div>
              <div style={{ fontSize: 15, fontWeight: 600, color: (v === "In progress" || v === "Active") ? "#fbbf24" : "#fff", fontFamily: fontMain, marginTop: 2 }}>{v}</div></div>
            ))}
          </div>
        </div>
      </div>
      <div style={{ flex: 1, padding: "14px 18px", overflowY: "auto" }}>
        {card.points && (
          <Glass style={{ padding: 16, marginBottom: 10 }} glow>
            <div style={{ fontSize: 12, color: T.textTer, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em" }}>Rewards Balance</div>
            <div style={{ display: "flex", alignItems: "baseline", gap: 8, marginTop: 6 }}>
              <div style={{ fontSize: 30, fontWeight: 700, color: T.accent, fontFamily: fontMain, letterSpacing: "-0.02em" }}>{card.points.bal}</div>
              <div style={{ fontSize: 14, color: T.textSec, fontFamily: fontMono }}>{card.points.cur}</div>
            </div>
            <div style={{ fontSize: 13, color: T.textTer, fontFamily: fontMain, marginTop: 4 }}>&asymp; {card.points.val}</div>
          </Glass>
        )}
        {(card.bonusStatus === "In progress" || card.bonusStatus === "Active") && (
          <Glass style={{ padding: 14, marginBottom: 10, borderColor: "rgba(251,191,36,0.2)" }}>
            <div style={{ fontSize: 13, fontWeight: 600, color: T.gold, fontFamily: fontMain }}>&hellip; {card.bonusDetail}</div>
          </Glass>
        )}
        <Glass style={{ padding: 14, marginBottom: 10 }}>
          <div style={{ fontSize: 13, fontWeight: 700, color: T.text, fontFamily: fontMain, marginBottom: 6 }}>About</div>
          <div style={{ fontSize: 14, color: T.textSec, fontFamily: fontMain, lineHeight: 1.7 }}>{card.intro}</div>
        </Glass>
        <Glass style={{ padding: 14, marginBottom: 10 }}>
          <div style={{ fontSize: 13, fontWeight: 700, color: T.text, fontFamily: fontMain, marginBottom: 8 }}>Benefits</div>
          {card.perks.map((p, i) => (
            <div key={i} style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 6 }}>
              <div style={{ width: 5, height: 5, borderRadius: "50%", background: T.accent }}/>
              <div style={{ fontSize: 14, color: T.textSec, fontFamily: fontMain }}>{p}</div>
            </div>
          ))}
        </Glass>
        {card.benefits && (
          <Glass style={{ padding: 14, marginBottom: 10, borderColor: usedT >= feeN ? `${T.accent}25` : `${T.gold}25` }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
              <div style={{ fontSize: 13, fontWeight: 700, color: T.text, fontFamily: fontMain }}>Credit Tracker</div>
              <div style={{ fontSize: 13, fontWeight: 600, color: usedT >= feeN ? T.accent : T.gold, fontFamily: fontMono }}>${usedT} / ${feeN}</div>
            </div>
            <div style={{ background: T.barTrack, borderRadius: 6, height: 7, overflow: "hidden", marginBottom: 4 }}>
              <div style={{ width: `${Math.min(100, (usedT / feeN) * 100)}%`, height: "100%", background: usedT >= feeN ? T.accent : T.gold, borderRadius: 6 }}/>
            </div>
            <div style={{ fontSize: 12, color: usedT >= feeN ? T.accent : T.textTer, fontFamily: fontMain, marginBottom: 14 }}>{usedT >= feeN ? "Annual fee covered" : `$${feeN - usedT} to break even`}</div>
            {card.benefits.map((b, i) => (
              <div key={i} style={{ marginBottom: 8 }}>
                <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 3 }}>
                  <div style={{ fontSize: 13, color: T.textSec, fontFamily: fontMain }}>{b.icon} {b.name}</div>
                  <div style={{ fontSize: 12, color: b.used >= b.total ? T.accent : T.textTer, fontFamily: fontMono, fontWeight: 600 }}>${b.used}/${b.total}</div>
                </div>
                <div style={{ background: T.barTrack, borderRadius: 3, height: 4, overflow: "hidden" }}>
                  <div style={{ width: `${(b.used / b.total) * 100}%`, height: "100%", background: b.used >= b.total ? T.accent : T.textTer, borderRadius: 3, opacity: b.used >= b.total ? 1 : 0.5 }}/>
                </div>
              </div>
            ))}
          </Glass>
        )}
        {card.cancelInfo && (
          <Glass style={{ padding: 14, borderColor: `${T.red}20` }}>
            <div style={{ fontSize: 13, fontWeight: 700, color: T.red, fontFamily: fontMain, marginBottom: 6 }}>Cancel Guide</div>
            <div style={{ fontSize: 14, color: T.textSec, fontFamily: fontMain, lineHeight: 1.6, marginBottom: 10 }}>{card.cancelInfo.reason}</div>
            {card.cancelInfo.steps.map((s, i) => (
              <div key={i} style={{ display: "flex", gap: 8, marginBottom: 6 }}>
                <div style={{ minWidth: 20, height: 20, borderRadius: "50%", background: `${T.red}15`, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 11, fontWeight: 700, color: T.red, fontFamily: fontMono, flexShrink: 0 }}>{i + 1}</div>
                <div style={{ fontSize: 14, color: T.textSec, fontFamily: fontMain }}>{s}</div>
              </div>
            ))}
          </Glass>
        )}
      </div>
    </div>
  );
}

// ============ ONBOARDING ============
function Onboarding({ onClose }) {
  const T = useTheme();
  const [step, setStep] = useState(0);
  const [sel, setSel] = useState({});
  const steps = [
    { title: "About you", sub: "Tailor recommendations", options: [["student", "Student"], ["early", "Early Career"], ["est", "Established"]] },
    { title: "Credit profile", sub: "Cards you can actually get", type: "credit" },
    { title: "Spending", sub: "Upload or enter manually", type: "spending" },
    { title: "Goals", sub: "What matters?", options: [["travel", "Travel"], ["cash", "Cashback"], ["both", "Both"]] },
    { title: "Your cards", sub: "Or start from zero", type: "cards" },
  ];
  const s = steps[step];
  const optStyle = (active) => ({ padding: "16px 18px", borderRadius: 14, marginBottom: 8, cursor: "pointer", background: active ? T.accentDim : T.card, border: `1px solid ${active ? T.accent + "40" : T.cardBorder}`, transition: "all 0.2s" });
  return (
    <div style={{ position: "absolute", inset: 0, background: T.bg, zIndex: 100, display: "flex", flexDirection: "column", borderRadius: 40, overflow: "hidden" }}>
      <div style={{ padding: "54px 20px 0" }}>
        <div style={{ display: "flex", gap: 4, marginBottom: 24 }}>
          {steps.map((_, i) => <div key={i} style={{ flex: 1, height: 3, borderRadius: 1, background: i <= step ? T.accent : T.barTrack }}/>)}
        </div>
        <div style={{ fontSize: 24, fontWeight: 700, color: T.text, fontFamily: fontMain, letterSpacing: "-0.02em" }}>{s.title}</div>
        <div style={{ fontSize: 15, color: T.textSec, fontFamily: fontMain, marginTop: 4 }}>{s.sub}</div>
      </div>
      <div style={{ flex: 1, padding: "20px 20px 0", overflowY: "auto" }}>
        {s.options && s.options.map(([id, label], i) => (
          <div key={i} onClick={() => setSel({ ...sel, [step]: id })} style={optStyle(sel[step] === id)}>
            <div style={{ fontSize: 16, fontWeight: 600, color: sel[step] === id ? T.accent : T.text, fontFamily: fontMain }}>{label}</div>
          </div>
        ))}
        {s.type === "credit" && (
          <div>
            <div style={{ fontSize: 12, fontWeight: 600, color: T.textSec, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 10 }}>US Credit History</div>
            {["No history", "Under 1 year", "1-3 years", "3+ years"].map((o, i) => (
              <div key={i} onClick={() => setSel({ ...sel, credit: i })} style={{ ...optStyle(sel.credit === i), fontSize: 15, fontFamily: fontMain, color: sel.credit === i ? T.accent : T.text }}>{o}</div>
            ))}
            <div style={{ fontSize: 12, fontWeight: 600, color: T.textSec, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em", marginTop: 18, marginBottom: 10 }}>Credit Score</div>
            {["Unknown", "Below 670", "670-739", "740+"].map((o, i) => (
              <div key={i} onClick={() => setSel({ ...sel, score: i })} style={{ ...optStyle(sel.score === i), fontSize: 15, fontFamily: fontMain, color: sel.score === i ? T.accent : T.text }}>{o}</div>
            ))}
          </div>
        )}
        {s.type === "spending" && (
          <div>
            <div style={{ padding: 24, borderRadius: 14, border: `2px dashed ${T.cardBorder}`, textAlign: "center", marginBottom: 16, cursor: "pointer" }}>
              <div style={{ fontSize: 28 }}>PDF</div>
              <div style={{ fontSize: 15, fontWeight: 600, color: T.text, fontFamily: fontMain, marginTop: 8 }}>Upload bank statement</div>
              <div style={{ fontSize: 13, color: T.textTer, fontFamily: fontMain, marginTop: 4 }}>PDF or CSV -- auto-categorized</div>
            </div>
            <div style={{ textAlign: "center", fontSize: 13, color: T.textTer, fontFamily: fontMain, marginBottom: 16 }}>-- or manually --</div>
            {["Rent", "Groceries", "Dining", "Gas", "Travel"].map((c, i) => (
              <div key={i} style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 8 }}>
                <div style={{ fontSize: 15, fontFamily: fontMain, color: T.textSec, width: 100 }}>{c}</div>
                <div style={{ flex: 1, padding: "10px 14px", borderRadius: 10, border: `1px solid ${T.cardBorder}`, fontSize: 15, fontFamily: fontMono, color: T.textTer, background: T.inputBg }}>$ /mo</div>
              </div>
            ))}
          </div>
        )}
        {s.type === "cards" && (
          <div>
            <div style={{ padding: "12px 16px", borderRadius: 12, border: `1px solid ${T.cardBorder}`, fontSize: 15, fontFamily: fontMain, color: T.textTer, background: T.inputBg, marginBottom: 16 }}>Search cards...</div>
            {allCards.map((c, i) => (
              <div key={i} style={{ display: "flex", alignItems: "center", gap: 10, padding: "12px 16px", borderRadius: 12, border: `1px solid ${T.accent}30`, background: T.accentDim, marginBottom: 6 }}>
                <div style={{ width: 8, height: 8, borderRadius: "50%", background: T.accent }}/>
                <div style={{ fontSize: 15, fontWeight: 600, color: T.text, fontFamily: fontMain, flex: 1 }}>{c.name}</div>
                <div style={{ fontSize: 13, color: T.accent, fontFamily: fontMono }}>OK</div>
              </div>
            ))}
          </div>
        )}
      </div>
      <div style={{ padding: "12px 20px 28px" }}>
        <div onClick={() => step < steps.length - 1 ? setStep(step + 1) : onClose()} style={{ cursor: "pointer", padding: "16px 0", borderRadius: 14, textAlign: "center", background: T.gradAccent, color: T.bg === "#f8f7f4" ? "#fff" : T.bg, fontSize: 16, fontWeight: 700, fontFamily: fontMain }}>
          {step < steps.length - 1 ? "Continue" : "Get Recommendations ->"}
        </div>
        {step > 0 && <div onClick={() => setStep(step - 1)} style={{ cursor: "pointer", textAlign: "center", marginTop: 12, fontSize: 14, color: T.textTer, fontFamily: fontMain }}>&larr; Back</div>}
      </div>
    </div>
  );
}

// ============ HOME ============
function Home({ setTab }) {
  const T = useTheme();
  const [showOnb, setShowOnb] = useState(false);

  // Live data
  const { user, query, model } = useUser();
  const { fullResponse, loading, error } = useRecommendations(user, query, { model });
  // Simulation is a separate, lazy fetch so Home renders fast
  const { simulation: sim } = useSimulation(user, { horizonMonths: 6 });
  const wallet = fullResponse?.wallet_snapshot;
  const optimalPath = sim?.optimal_path || [];
  const bestCard = fullResponse?.best_card;

  // Format profile stats
  const userTypeLabel = user?.user_type ? user.user_type[0].toUpperCase() + user.user_type.slice(1) : "—";
  const goalLabel = user?.goal === "travel" ? "Travel" : user?.goal === "cashback" ? "Cashback" : "Travel+Cash";
  const monthlySpend = wallet?.total_monthly_spend || (user?.monthly_spend ? Object.values(user.monthly_spend).reduce((a, b) => a + (b || 0), 0) : 0);
  const fiveTwentyFour = wallet?.chase_524_status || (user?.held_cards ? `${user.held_cards.length}/24` : "0/24");

  // Today's date
  const today = new Date();
  const todayStr = today.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  const greeting = today.getHours() < 12 ? "Good morning" : today.getHours() < 18 ? "Good afternoon" : "Good evening";

  // Total EV from optimal path
  const totalEv = optimalPath.length > 0 ? optimalPath[optimalPath.length - 1].cumulative_ev : null;
  const userName = user?.name || "there";
  const initial = userName[0]?.toUpperCase() || "A";

  return (
    <div style={{ padding: "0 16px 24px", overflowY: "auto", height: "calc(100% - 52px)", position: "relative" }}>
      {showOnb && <Onboarding onClose={() => setShowOnb(false)} />}
      <div style={{ padding: "16px 0 14px", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div>
          <div style={{ fontSize: 12, color: T.textTer, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.12em" }}>
            {todayStr}
            {loading && <span style={{ marginLeft: 8, color: T.accent }}>LOADING</span>}
            {!loading && fullResponse && <span style={{ marginLeft: 8, color: T.accent }}>● LIVE</span>}
          </div>
          <div style={{ fontSize: 26, fontWeight: 700, color: T.text, fontFamily: fontMain, marginTop: 4, letterSpacing: "-0.03em" }}>{greeting}, {userName}</div>
        </div>
        <div onClick={() => setTab("profile")} style={{ cursor: "pointer", width: 38, height: 38, borderRadius: "50%", background: T.gradAccent, display: "flex", alignItems: "center", justifyContent: "center", color: T.bg === "#f8f7f4" ? "#fff" : T.bg, fontWeight: 700, fontSize: 15, fontFamily: fontMain }}>{initial}</div>
      </div>
      <Glass style={{ padding: 16, marginBottom: 12 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
          <div style={{ fontSize: 12, fontWeight: 600, color: T.textTer, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em" }}>Profile</div>
          <div onClick={() => setTab("profile")} style={{ cursor: "pointer", fontSize: 13, color: T.accent, fontFamily: fontMain, fontWeight: 600 }}>Edit</div>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 6 }}>
          {[
            ["TYPE", userTypeLabel],
            ["SCORE", user?.credit_score ? `${user.credit_score}` : "—"],
            ["HISTORY", `${user?.credit_history_years || 0} yr${user?.credit_history_years !== 1 ? 's' : ''}`],
            ["SPEND", monthlySpend ? `$${Math.round(monthlySpend).toLocaleString()}/mo` : "—"],
            ["GOAL", goalLabel],
            ["5/24", fiveTwentyFour.split(' ')[0]],
          ].map(([l, v], i) => (
            <div key={i} style={{ background: T.shimmerSub, borderRadius: 10, padding: "6px 10px" }}>
              <div style={{ fontSize: 10, color: T.textTer, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em" }}>{l}</div>
              <div style={{ fontSize: 13, fontWeight: 600, color: T.text, fontFamily: fontMain, marginTop: 2 }}>{v}</div>
            </div>
          ))}
        </div>
      </Glass>
      <div onClick={() => setTab("simulate")} style={{ cursor: "pointer", background: T.accentDim, borderRadius: 16, padding: 18, marginBottom: 12, border: `1px solid ${T.accent}20`, position: "relative", overflow: "hidden" }}>
        <div style={{ position: "absolute", top: -30, right: -30, width: 100, height: 100, borderRadius: "50%", background: `radial-gradient(circle, ${T.accent}10, transparent)` }}/>
        <div style={{ fontSize: 11, color: T.accent, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.12em", fontWeight: 600 }}>Optimal Path {loading ? "· computing" : ""}</div>
        <div style={{ fontSize: 20, fontWeight: 700, color: T.text, fontFamily: fontMain, marginTop: 6, letterSpacing: "-0.02em" }}>
          {totalEv != null ? `$${Math.round(totalEv).toLocaleString()}` : (loading ? "..." : "$3,435")} first-year EV
        </div>
        <div style={{ display: "flex", gap: 12, marginTop: 10, flexWrap: "wrap" }}>
          {(optimalPath.length > 0 ? optimalPath.slice(0, 3).map((s) => [
            s.month === 0 ? "NOW" : `+${s.month}MO`,
            // Abbreviate card names
            s.card_name.split(' ').slice(-2).join(' ').slice(0, 14),
          ]) : [["NOW", "CSP"], ["JUN", "Amex Gold"], ["NOV", "Venture X"]]).map(([l, v], i) => (
            <div key={i} style={{ background: T.shimmerSub, borderRadius: 8, padding: "4px 10px" }}>
              <div style={{ fontSize: 10, color: T.textTer, fontFamily: fontMono, letterSpacing: "0.1em" }}>{l}</div>
              <div style={{ fontSize: 13, fontWeight: 600, color: T.text, fontFamily: fontMain, marginTop: 1 }}>{v}</div>
            </div>
          ))}
        </div>
        <div style={{ fontSize: 13, color: T.accent, marginTop: 10, fontFamily: fontMain }}>Tap to explore timeline &rarr;</div>
      </div>
      <Glass style={{ padding: 16, marginBottom: 12 }}>
        <div style={{ fontSize: 12, fontWeight: 600, color: T.textTer, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 12 }}>Active Tasks</div>
        {(() => {
          const liveTasks = (wallet?.active_bonus_chases || []).map((b) => {
            const total = (b.min_spend_required || 0);
            const earned = total - (b.spend_remaining || 0);
            const pct = total > 0 ? Math.max(0, Math.min(100, Math.round((earned / total) * 100))) : 0;
            return {
              name: `${b.card || 'Card'} min spend`,
              val: total > 0 ? `$${earned.toLocaleString()} / $${total.toLocaleString()}` : `$${(b.spend_remaining || 0).toLocaleString()} remaining`,
              days: b.days_left != null ? `${b.days_left}d` : "",
              pct,
              u: (b.days_left != null && b.days_left <= 14),
            };
          });
          const tasks = liveTasks.length > 0 ? liveTasks : [
            { name: "No active bonus chases", val: "Add a card with an unearned bonus to track here", days: "", pct: 0, u: false },
          ];
          return tasks.map((tk, i) => (
            <div key={i} style={{ marginBottom: i < tasks.length - 1 ? 12 : 0 }}>
              <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 4 }}>
                <div style={{ fontSize: 14, fontWeight: 600, color: T.text, fontFamily: fontMain }}>{tk.name}</div>
                {tk.days && <div style={{ fontSize: 12, color: tk.u ? T.red : T.gold, fontWeight: 600, fontFamily: fontMono }}>{tk.days}</div>}
              </div>
              {tk.pct > 0 && (
                <div style={{ background: T.barTrack, borderRadius: 4, height: 5, overflow: "hidden" }}>
                  <div style={{ width: `${tk.pct}%`, height: "100%", background: T.gradAccent, borderRadius: 4 }}/>
                </div>
              )}
              <div style={{ fontSize: 12, color: T.textTer, fontFamily: fontMono, marginTop: 3 }}>{tk.val}</div>
            </div>
          ));
        })()}
      </Glass>
      <Glass onClick={() => setTab("today")} style={{ padding: 16 }}>
        <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 10 }}>
          <div style={{ fontSize: 12, fontWeight: 600, color: T.textTer, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em" }}>Spending</div>
          <div style={{ fontSize: 13, color: T.accent, fontFamily: fontMain, fontWeight: 600 }}>Card picker &rarr;</div>
        </div>
        {cats.slice(0, 4).map((c, i) => (
          <div key={i} style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 5 }}>
            <div style={{ fontSize: 14, width: 20 }}>{c.icon}</div>
            <div style={{ fontSize: 13, color: T.textSec, fontFamily: fontMain, width: 70 }}>{c.cat}</div>
            <div style={{ flex: 1, background: T.barTrack, borderRadius: 3, height: 4, overflow: "hidden" }}>
              <div style={{ width: `${30 + i * 15}%`, height: "100%", background: T.accent, borderRadius: 3, opacity: 0.6 }}/>
            </div>
            <div style={{ fontSize: 12, color: T.textTer, fontFamily: fontMono, width: 45, textAlign: "right" }}>{c.amount}</div>
          </div>
        ))}
      </Glass>
    </div>
  );
}

// ── Transform backend decision_tree → UI-friendly node ──────────────
function transformTree(node, optimalIds = new Set(), depth = 0) {
  if (!node) return null;
  const cumStr = node.cumulative_ev != null
    ? (node.is_valid ? `$${Math.round(node.cumulative_ev).toLocaleString()}` : 'BLOCKED')
    : null;
  return {
    label: node.card_name || (depth === 0 ? `Today · ${node.chase_524_status || ''}` : 'Unknown'),
    ev: cumStr,
    cumEv: node.cumulative_ev != null ? `$${Math.round(node.cumulative_ev).toLocaleString()}` : null,
    month: node.month,
    valid: node.is_valid,
    best: optimalIds.has(node.card_applied),
    children: (node.children || []).slice(0, 4).map((c) => transformTree(c, optimalIds, depth + 1)),
  };
}

// ============ NEXT CARD (Live top-10 recs + per-card trends + horizon plan) ============
function NextCardScreen({ isDark, setTab }) {
  const T = useTheme();
  const [showCount, setShowCount] = useState(3);          // cycles 3 → 10 → 20
  const [expandedIdx, setExpandedIdx] = useState(null);   // which card's trend is open
  const horizon = 6;                                       // fixed — 6-month plan

  const { user, query, model } = useUser();

  // Three parallel data sources:
  //   rec = LLM-reasoned (3-5 candidates with rationale), fast when sim is skipped
  //   top = all-cards ranked by EV (up to 10, no LLM, fast)
  //   sim = lazy multi-card simulation (only for Multi-Card Plan section)
  const { fullResponse, loading: recLoading, error: recError } = useRecommendations(user, query, { model });
  const { cards: topCards, total: topTotal, loading: topLoading, error: topError } = useTopCards(user, 20);
  const { simulation: sim, loading: simLoading } = useSimulation(user, { horizonMonths: horizon });

  // Merge: use LLM rationale when available; fall back to ranked-only entries for cards 4-10.
  // LLM candidates only carry {net_ev, rationale, warnings, trend} — spread in the matching
  // rank row first so structural fields (annual_fee, signup_bonus_points, min_spend,
  // ev_breakdown, issuer) survive when the user expands an LLM-sourced row.
  const llmCandidates = (fullResponse?.all_candidates || []).filter((c) => c.is_valid);
  const llmIds = new Set(llmCandidates.map((c) => c.card_id));
  const rankById = new Map(topCards.map((c) => [c.card_id, c]));
  // Sort by net_ev so the list stays EV-ranked after the LLM response lands
  // (the LLM returns candidates in its own order, not by EV).
  const mergedCards = [
    ...llmCandidates.map((c) => ({ ...(rankById.get(c.card_id) || {}), ...c, source: 'llm', rationale: c.rationale || '' })),
    ...topCards.filter((c) => !llmIds.has(c.card_id)).map((c) => ({ ...c, source: 'rank' })),
  ]
    .filter((c) => (c.net_ev || 0) > 0)
    .sort((a, b) => (b.net_ev || 0) - (a.net_ev || 0))
    .slice(0, 20);

  const visible = mergedCards.slice(0, showCount);
  const livePath = (sim?.optimal_path || []).filter((s) => s.month < horizon);
  const liveActions = sim?.time_sensitive_actions || [];
  const liveTotalEv = livePath.length > 0 ? livePath[livePath.length - 1].cumulative_ev : null;
  return (
    <div style={{ padding: "0 16px 24px", overflowY: "auto", height: "calc(100% - 52px)" }}>
      <div style={{ padding: "16px 0 8px", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div>
          <div style={{ fontSize: 24, fontWeight: 700, color: T.text, fontFamily: fontMain, letterSpacing: "-0.03em" }}>Next Card</div>
          <div style={{ fontSize: 13, color: T.textSec, fontFamily: fontMain, marginTop: 2 }}>Personalized picks ranked by first-year value</div>
        </div>
        {(recLoading || topLoading) && mergedCards.length === 0 && (
          <div style={{ fontSize: 10, color: T.accent, fontFamily: fontMono, display: "flex", alignItems: "center", gap: 6 }}>
            <div style={{ width: 6, height: 6, borderRadius: "50%", background: T.accent, animation: "pulse 1.2s ease-in-out infinite" }}/>
            LIVE
          </div>
        )}
      </div>
      <style>{`@keyframes pulse { 0%, 100% { opacity: 0.3; } 50% { opacity: 1; } } @keyframes shimmer { 0% { background-position: -200% 0; } 100% { background-position: 200% 0; } }`}</style>

      {/* Top cards */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
        <div style={{ fontSize: 12, fontWeight: 600, color: T.textTer, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em" }}>
          Open Next · Top {Math.min(showCount, mergedCards.length)} of {mergedCards.length}
        </div>
        {mergedCards.length > 3 && (
          <div style={{ display: "flex", gap: 4, background: T.shimmerSub, padding: 3, borderRadius: 8 }}>
            {[3, 10, 20].map((n) => {
              const disabled = n > mergedCards.length && n !== showCount;
              const active = showCount === n;
              return (
                <div
                  key={n}
                  onClick={() => !disabled && setShowCount(n)}
                  style={{
                    cursor: disabled ? "default" : "pointer",
                    padding: "4px 10px", borderRadius: 6,
                    fontSize: 10, fontWeight: 700, fontFamily: fontMono,
                    background: active ? T.panel : "transparent",
                    color: active ? T.accent : (disabled ? T.textTer : T.textSec),
                    opacity: disabled ? 0.5 : 1,
                  }}>
                  {n}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {(recLoading || topLoading) && mergedCards.length === 0 && (
        <>
          {[0, 1, 2].map((i) => (
            <div key={`skel-${i}`} style={{ marginBottom: 10, borderRadius: 14, padding: 16, background: `linear-gradient(90deg, ${T.shimmerSub} 0%, ${T.shimmer} 50%, ${T.shimmerSub} 100%)`, backgroundSize: "200% 100%", animation: "shimmer 1.8s ease-in-out infinite", height: 90, border: `1px solid ${T.cardBorder}` }}/>
          ))}
          <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMono, textAlign: "center", marginBottom: 12 }}>
            Scraping live offers, calling LLM, ranking {topTotal || "all"} cards (5-15s)…
          </div>
        </>
      )}

      {(recError && topError) && (
        <Glass style={{ padding: 14, marginBottom: 12, borderColor: `${T.red}40`, background: `${T.red}10` }}>
          <div style={{ fontSize: 13, fontWeight: 700, color: T.red, fontFamily: fontMain }}>Backend unavailable</div>
          <div style={{ fontSize: 12, color: T.textSec, fontFamily: fontMain, marginTop: 4 }}>{String(recError || topError).slice(0, 150)}</div>
        </Glass>
      )}

      {visible.map((c, i) => {
        const isOpen = expandedIdx === i;
        const trend = c.trend;
        const atHigh = trend?.is_at_high;
        const borderColor = i === 0 ? `${T.accent}40` : T.cardBorder;
        return (
          <div key={c.card_id} style={{ marginBottom: 10 }}>
            <Glass
              onClick={() => setExpandedIdx(isOpen ? null : i)}
              style={{ padding: 14, cursor: "pointer", borderRadius: isOpen ? "14px 14px 0 0" : 14, borderColor, background: i === 0 ? T.accentDim : T.card }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMono, letterSpacing: "0.1em" }}>
                    #{i + 1} · {c.source === 'llm' ? "LLM pick" : "RANKED"}
                  </div>
                  <div style={{ fontSize: 15, fontWeight: 700, color: T.text, fontFamily: fontMain, marginTop: 2, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {c.card_name}
                  </div>
                  <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMono, marginTop: 2 }}>{c.issuer}</div>
                </div>
                <div style={{ textAlign: "right", marginLeft: 8 }}>
                  <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMono }}>EV</div>
                  <div style={{ fontSize: 16, fontWeight: 700, color: T.accent, fontFamily: fontMono, fontVariantNumeric: "tabular-nums" }}>
                    ${Math.round(c.net_ev || 0).toLocaleString()}
                  </div>
                </div>
              </div>
              <div style={{ display: "flex", gap: 14, marginTop: 10, alignItems: "center" }}>
                {[
                  ["BONUS", formatBonus(c, 'short')],
                  ["FEE", c.annual_fee ? `$${c.annual_fee.toFixed(0)}` : "$0"],
                  ["SPEND", c.min_spend ? `$${(c.min_spend / 1000).toFixed(0)}K / ${c.min_spend_months || 3}mo` : "None"],
                ].map(([l, v], j) => (
                  <div key={j}>
                    <div style={{ fontSize: 10, color: T.textTer, fontFamily: fontMono, letterSpacing: "0.1em" }}>{l}</div>
                    <div style={{ fontSize: 13, fontWeight: 600, color: T.text, fontFamily: fontMain, marginTop: 2 }}>{v}</div>
                  </div>
                ))}
                {atHigh && (
                  <div style={{ marginLeft: "auto", padding: "3px 8px", borderRadius: 6, background: `${T.accent}20`, color: T.accent, fontSize: 10, fontWeight: 700, fontFamily: fontMono }}>★ AT HIGH</div>
                )}
              </div>
              {c.warnings && c.warnings.length > 0 && (
                <div style={{ fontSize: 12, color: T.gold, marginTop: 8, fontFamily: fontMain }}>
                  ⚠ {c.warnings[0].message || c.warnings[0].rule_name}
                </div>
              )}
            </Glass>
            {isOpen && (
              <div style={{ background: T.surface, border: `1px solid ${borderColor}`, borderTop: "none", borderRadius: "0 0 14px 14px", padding: 14 }}>
                {c.rationale && (
                  <>
                    <div style={{ fontSize: 12, fontWeight: 700, color: T.text, fontFamily: fontMain, marginBottom: 4 }}>Why this card</div>
                    <div style={{ fontSize: 13, color: T.textSec, fontFamily: fontMain, lineHeight: 1.5, marginBottom: 12 }}>{c.rationale}</div>
                  </>
                )}
                {trend && (
                  <>
                    <div style={{ fontSize: 12, fontWeight: 700, color: T.text, fontFamily: fontMain, marginBottom: 6 }}>Bonus History</div>
                    <TrendChart cardName={c.card_name} theme={T} />
                  </>
                )}
                {!trend && (
                  <div style={{ fontSize: 12, color: T.textTer, fontFamily: fontMono, padding: 8 }}>No trend history available for this card.</div>
                )}
              </div>
            )}
          </div>
        );
      })}

      {/* Time-sensitive actions */}
      {liveActions.length > 0 && (
        <Glass style={{ padding: 14, marginTop: 12, marginBottom: 12, borderColor: `${T.red}20` }}>
          <div style={{ fontSize: 12, fontWeight: 600, color: T.red, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 8 }}>Act Now</div>
          {liveActions.map((a, i) => (
            <div key={i} style={{ padding: "6px 0", fontSize: 12, color: T.textSec, fontFamily: fontMain }}>
              <div style={{ fontWeight: 600, color: T.gold }}>• {a.description || a.action}</div>
              {a.days_until != null && <div style={{ color: T.textTer, fontFamily: fontMono, fontSize: 11, marginTop: 2 }}>{a.days_until} days left</div>}
            </div>
          ))}
        </Glass>
      )}

      {/* Optimal multi-card plan — 6 months fixed */}
      <div style={{ marginTop: 16, marginBottom: 8 }}>
        <div style={{ fontSize: 12, fontWeight: 600, color: T.textTer, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em" }}>Multi-Card Plan · 6 mo</div>
      </div>

      <Glass style={{ padding: 16, marginBottom: 16 }} glow>
        <div style={{ fontSize: 11, color: T.accent, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.12em", fontWeight: 600, marginBottom: 6 }}>
          Optimal {horizon}-Month Sequence
        </div>
        <div style={{ fontSize: 13, color: T.textSec, fontFamily: fontMain, marginBottom: 12, lineHeight: 1.4 }}>
          Open these cards in this order to maximize total first-year value, respecting 5/24 and other constraints.
        </div>
        {livePath.length > 0 ? (
          livePath.map((s, i) => (
            <div key={i} style={{ display: "flex", gap: 12, marginBottom: 10 }}>
              <div style={{ display: "flex", flexDirection: "column", alignItems: "center", width: 14 }}>
                <div style={{ width: 10, height: 10, borderRadius: "50%", background: T.accent, flexShrink: 0 }}/>
                {i < livePath.length - 1 && <div style={{ width: 1, flex: 1, background: T.treeLine, minHeight: 30 }}/>}
              </div>
              <div style={{ flex: 1 }}>
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <div style={{ fontSize: 14, fontWeight: 700, color: T.text, fontFamily: fontMain }}>{s.card_name}</div>
                  <div style={{ fontSize: 13, fontWeight: 700, color: T.accent, fontFamily: fontMono }}>
                    {i === 0 ? `$${Math.round(s.cumulative_ev).toLocaleString()}` : `+$${Math.round(s.cumulative_ev - livePath[i-1].cumulative_ev).toLocaleString()}`}
                  </div>
                </div>
                <div style={{ fontSize: 12, color: T.textTer, fontFamily: fontMono, marginTop: 1 }}>
                  {s.month === 0 ? "Now" : `Month +${s.month}`}
                </div>
              </div>
            </div>
          ))
        ) : (
          <div style={{ fontSize: 13, color: T.textTer, fontFamily: fontMain, padding: "10px 0" }}>
            {recLoading ? "Computing optimal sequence…" : "No multi-card plan available within this horizon."}
          </div>
        )}
        {liveTotalEv != null && (
          <div style={{ borderTop: `1px solid ${T.cardBorder}`, paddingTop: 10, marginTop: 4, display: "flex", justifyContent: "space-between" }}>
            <div style={{ fontSize: 13, fontWeight: 600, color: T.textSec, fontFamily: fontMain }}>Total First-Year EV</div>
            <div style={{ fontSize: 18, fontWeight: 700, color: T.accent, fontFamily: fontMain }}>
              ${Math.round(liveTotalEv).toLocaleString()}
            </div>
          </div>
        )}
      </Glass>
    </div>
  );
}

// ============ TODAY (Use Today - Card Picker) ============
function Today({ isDark }) {
  const T = useTheme();
  const [pieSel, setPieSel] = useState(null);
  const [qsI, setQsI] = useState("");
  const [qsR, setQsR] = useState(null);
  const search = (txt) => { const q = (txt || qsI).toLowerCase(); const m = quickM.find(x => x.name.toLowerCase().includes(q)); setQsR(m || { name: q || "?", icon: "\u{1F3F7}\u{FE0F}", card: "Chase Sapphire Preferred", reason: "Default CSP -- min spend priority" }); };
  return (
    <div style={{ padding: "0 16px 24px", overflowY: "auto", height: "calc(100% - 52px)" }}>
      <div style={{ padding: "16px 0 12px" }}>
        <div style={{ fontSize: 24, fontWeight: 700, color: T.text, fontFamily: fontMain, letterSpacing: "-0.03em" }}>Use Today</div>
      </div>
      <Glass style={{ padding: 16, marginBottom: 12, borderColor: `${T.accent}20` }} glow>
        <div style={{ fontSize: 12, fontWeight: 600, color: T.accent, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 10 }}>Quick Spend</div>
        <div style={{ display: "flex", gap: 8 }}>
          <input value={qsI} onChange={e => { setQsI(e.target.value); setQsR(null); }} onKeyDown={e => e.key === "Enter" && search()} placeholder="Where are you spending?" style={{ flex: 1, padding: "12px 16px", borderRadius: 12, border: `1px solid ${T.cardBorder}`, fontSize: 15, fontFamily: fontMain, outline: "none", background: T.inputBg, color: T.text }}/>
          <div onClick={() => search()} style={{ cursor: "pointer", width: 44, height: 44, borderRadius: 12, background: T.accent, display: "flex", alignItems: "center", justifyContent: "center" }}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke={T.bg === "#f8f7f4" ? "#fff" : T.bg} strokeWidth="2.5"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
          </div>
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 10 }}>
          {quickM.map((m, i) => (
            <div key={i} onClick={() => { setQsI(m.name); search(m.name); }} style={{ cursor: "pointer", padding: "6px 12px", borderRadius: 20, background: T.shimmerSub, border: `1px solid ${T.cardBorder}`, fontSize: 13, color: T.textSec, fontFamily: fontMain }}>{m.icon} {m.name}</div>
          ))}
        </div>
      </Glass>
      {qsR && (
        <Glass style={{ padding: 16, marginBottom: 12, borderColor: `${T.accent}30` }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 10 }}>
            <div style={{ fontSize: 26 }}>{qsR.icon}</div>
            <div style={{ fontSize: 17, fontWeight: 700, color: T.text, fontFamily: fontMain }}>{qsR.name}</div>
          </div>
          <div style={{ background: T.accentDim, borderRadius: 12, padding: "12px 14px", border: `1px solid ${T.accent}25` }}>
            <div style={{ fontSize: 15, color: T.accent, fontFamily: fontMain, fontWeight: 700, marginBottom: 3 }}>&rarr; {qsR.card}</div>
            <div style={{ fontSize: 14, color: T.textSec, fontFamily: fontMain, lineHeight: 1.5 }}>{qsR.reason}</div>
          </div>
        </Glass>
      )}
      <div style={{ padding: "8px 14px", background: `${T.gold}12`, borderRadius: 12, border: `1px solid ${T.gold}20`, marginBottom: 14 }}>
        <div style={{ fontSize: 13, color: T.gold, fontFamily: fontMain }}><strong>Bonus chase mode</strong> -- most spend &rarr; CSP</div>
      </div>
      <div style={{ fontSize: 12, fontWeight: 600, color: T.textTer, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 10 }}>By Category</div>
      <PieChart selected={pieSel} onSelect={i => setPieSel(pieSel === i ? null : i)} isDark={isDark} />
      {pieSel !== null && (
        <Glass style={{ padding: 14, marginTop: 14 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
            <div style={{ fontSize: 22 }}>{cats[pieSel].icon}</div>
            <div>
              <div style={{ fontSize: 15, fontWeight: 700, color: T.text, fontFamily: fontMain }}>{cats[pieSel].cat}</div>
              <div style={{ fontSize: 13, color: T.textTer, fontFamily: fontMono }}>{cats[pieSel].amount}/mo</div>
            </div>
          </div>
          <div style={{ background: T.accentDim, borderRadius: 10, padding: "10px 12px", border: `1px solid ${T.accent}20` }}>
            <div style={{ fontSize: 14, color: T.accent, fontFamily: fontMain, fontWeight: 600 }}>&rarr; {cats[pieSel].card}</div>
            <div style={{ fontSize: 13, color: T.textSec, fontFamily: fontMain, marginTop: 2 }}>{cats[pieSel].reason}</div>
          </div>
        </Glass>
      )}
    </div>
  );
}

// ============ CARDS ============
function CardsScreen({ setTab }) {
  const T = useTheme();
  const [det, setDet] = useState(null);
  const { user } = useUser();

  // Personalized: the user's actual held cards, colored by issuer
  const issuerColorMap = {
    "Chase": "#1e3a5f", "Amex": "#3d3d4a", "Citi": "#002d72", "Capital One": "#d03027",
    "Bank of America": "#012169", "Barclays": "#00aeef", "US Bank": "#1a4980",
    "Discover": "#ff6000", "Wells Fargo": "#b31b1b", "Bilt": "#2a2a3e",
  };
  const display = (user.held_cards || []).map((c) => ({
    name: c.card_name,
    short: c.card_name.split(' ').slice(-1)[0].slice(0, 5),
    color: issuerColorMap[c.issuer] || "#2a2a3e",
    fee: c.annual_fee ? `$${c.annual_fee}/yr` : "$0 AF",
    network: c.issuer,
    opened: c.opened_date,
    card_id: c.card_id,
    intro: `${c.card_name} (opened ${c.opened_date})`,
    perks: [], benefits: null, bonusStatus: c.bonus_earned ? "Completed" : "In progress",
  }));

  // Fetch real card metadata for each held card to power the category picker
  const [heldDetails, setHeldDetails] = useState([]);
  useEffect(() => {
    let cancelled = false;
    Promise.all(
      (user.held_cards || []).map((h) =>
        fetch(`/api/cards/${encodeURIComponent(h.card_id)}`)
          .then((r) => r.ok ? r.json() : null).catch(() => null)
      )
    ).then((results) => {
      if (!cancelled) setHeldDetails(results.filter(Boolean));
    });
    return () => { cancelled = true; };
  }, [JSON.stringify((user.held_cards || []).map((h) => h.card_id))]);

  const catIcons = { rent: "🏠", grocery: "🛒", dining: "🍽️", gas: "⛽", travel: "✈️", streaming: "📺", online_shopping: "📦", transit: "🚇", other: "📦" };
  const livePicks = Object.entries(user.monthly_spend || {})
    .filter(([_, amt]) => amt > 0)
    .map(([cat, amount]) => {
      let best = null, bestScore = -1, reason = "";
      for (const d of heldDetails) {
        const mult = (d.category_multipliers || {})[cat];
        const rate = mult != null ? mult : (d.base_rate || 1);
        const cpp = d.point_value_cpp || 1;
        const score = rate * cpp;
        if (score > bestScore) {
          bestScore = score; best = d;
          reason = mult != null ? `${rate}x on ${cat} @ ${cpp}cpp` : `Base ${rate}x @ ${cpp}cpp`;
        }
      }
      return {
        cat: cat.charAt(0).toUpperCase() + cat.slice(1).replace(/_/g, ' '),
        amount: `$${amount}`,
        icon: catIcons[cat] || "•",
        card: best?.name || "None held",
        reason: heldDetails.length > 0 ? reason : "Add cards to Profile to get picks",
      };
    })
    .sort((a, b) => parseInt(b.amount.slice(1)) - parseInt(a.amount.slice(1)));

  // Identify cancel candidates: held cards with fee > 0 that have bonus earned
  const cancelCandidates = display.filter((c) => {
    const held = user.held_cards.find((h) => h.card_id === c.card_id);
    return held && held.annual_fee > 0 && held.bonus_earned;
  });
  const cancelCard = cancelCandidates[0] && {
    ...cancelCandidates[0],
    fee: cancelCandidates[0].fee,
    feeDate: "Next renewal",
    intro: `You've earned the bonus. Consider downgrading or canceling before the next fee posts.`,
    cancelInfo: {
      reason: "Annual fee may no longer be justified.",
      steps: ["Call retention — ask for an offer", "Consider downgrading to a $0 card in the same family", "If denied: cancel before fee posts", "Redeem points/cashback first"],
    },
  };

  if (det) return <CardDetail card={det} onClose={() => setDet(null)} />;
  return (
    <div style={{ padding: "0 16px 24px", overflowY: "auto", height: "calc(100% - 52px)" }}>
      <div style={{ padding: "16px 0 14px" }}>
        <div style={{ fontSize: 24, fontWeight: 700, color: T.text, fontFamily: fontMain, letterSpacing: "-0.03em" }}>Cards</div>
      </div>
      <div style={{ fontSize: 12, fontWeight: 600, color: T.textTer, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 8 }}>
        My Cards · {display.length}
      </div>
      {display.length === 0 ? (
        <Glass style={{ padding: 20, marginBottom: 16, textAlign: "center" }}>
          <div style={{ fontSize: 13, color: T.textTer, fontFamily: fontMain, marginBottom: 10 }}>
            You haven't added any cards yet.
          </div>
          <div onClick={() => setTab && setTab("profile")} style={{ display: "inline-block", padding: "8px 14px", borderRadius: 8, background: T.gradAccent, color: T.bg === "#f8f7f4" ? "#fff" : T.bg, fontWeight: 700, fontSize: 12, cursor: "pointer" }}>
            Add cards in Profile →
          </div>
        </Glass>
      ) : (
        display.map((c, i) => (
          <div key={c.card_id || i} onClick={() => setDet(c)} style={{ cursor: "pointer", background: `linear-gradient(135deg, ${c.color}, ${c.color}cc)`, borderRadius: 14, padding: "14px 16px", marginBottom: 6, display: "flex", justifyContent: "space-between", alignItems: "center", border: "1px solid rgba(255,255,255,0.08)" }}>
            <div>
              <div style={{ fontSize: 15, fontWeight: 700, color: "#fff", fontFamily: fontMain }}>{c.name}</div>
              <div style={{ display: "flex", gap: 10, marginTop: 3 }}>
                <div style={{ fontSize: 12, color: "rgba(255,255,255,0.6)", fontFamily: fontMono }}>{c.fee}</div>
                {c.opened && <div style={{ fontSize: 11, color: "rgba(255,255,255,0.5)", fontFamily: fontMono }}>Opened {c.opened}</div>}
              </div>
            </div>
            <div style={{ color: "rgba(255,255,255,0.4)", fontSize: 18 }}>&rsaquo;</div>
          </div>
        ))
      )}
      {/* Personalized Daily Category Picker */}
      <div style={{ fontSize: 12, fontWeight: 600, color: T.textTer, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 8 }}>Which Card to Use</div>
      {livePicks.length === 0 ? (
        <Glass style={{ padding: 14, marginBottom: 16, textAlign: "center" }}>
          <div style={{ fontSize: 13, color: T.textTer, fontFamily: fontMain }}>
            Add monthly spend in Profile to get personalized picks.
          </div>
        </Glass>
      ) : (
        <Glass style={{ padding: 14, marginBottom: 16 }}>
          {livePicks.map((c, i) => (
            <div key={i} style={{ display: "flex", alignItems: "center", gap: 10, padding: "8px 0", borderBottom: i < livePicks.length - 1 ? `1px solid ${T.cardBorder}` : "none" }}>
              <div style={{ fontSize: 18, width: 26 }}>{c.icon}</div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 13, fontWeight: 600, color: T.text, fontFamily: fontMain }}>{c.cat}</div>
                <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMono }}>{c.amount}/mo</div>
              </div>
              <div style={{ textAlign: "right", flex: "0 0 50%" }}>
                <div style={{ fontSize: 12, fontWeight: 700, color: T.accent, fontFamily: fontMain, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{c.card}</div>
                <div style={{ fontSize: 10, color: T.textTer, fontFamily: fontMono, marginTop: 2 }}>{c.reason}</div>
              </div>
            </div>
          ))}
        </Glass>
      )}

      {/* CTA to Next Card tab */}
      <div onClick={() => setTab && setTab("simulate")} style={{ cursor: "pointer", background: T.accentDim, borderRadius: 14, padding: 14, marginBottom: 16, border: `1px solid ${T.accent}20`, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div>
          <div style={{ fontSize: 11, color: T.accent, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.12em", fontWeight: 600 }}>Looking for your next card?</div>
          <div style={{ fontSize: 14, color: T.text, fontFamily: fontMain, marginTop: 4 }}>See personalized recommendations →</div>
        </div>
        <div style={{ fontSize: 22, color: T.accent, fontFamily: fontMain }}>→</div>
      </div>

      {cancelCard && (
        <>
          <div style={{ fontSize: 12, fontWeight: 600, color: T.red, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 8 }}>Consider Canceling</div>
          <Glass onClick={() => setDet(cancelCard)} style={{ padding: "14px 16px", borderColor: `${T.red}20`, cursor: "pointer" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <div>
                <div style={{ fontSize: 15, fontWeight: 700, color: T.text, fontFamily: fontMain }}>{cancelCard.name}</div>
                <div style={{ fontSize: 13, color: T.red, fontFamily: fontMono }}>{cancelCard.fee} · Next renewal</div>
              </div>
              <div style={{ fontSize: 13, color: T.red, fontFamily: fontMain, fontWeight: 600 }}>Review &rsaquo;</div>
            </div>
          </Glass>
        </>
      )}
    </div>
  );
}

// ============ REMINDERS (Updated with Cancellations) ============
function RemindersScreen() {
  const T = useTheme();
  const typeColors = {
    urgent: T.red, bonus: T.gold, fee: T.orange, cancel: T.red,
    action: T.accent, offer: T.blue, info: T.textTer, future: T.purple,
    bonus_deadline: T.gold, fee_posting: T.orange, retention_call: T.orange,
    downgrade: T.red, offer_expiring: T.blue,
  };
  const typeIcons = {
    urgent: "!!!", bonus: "SUB", fee: "$AF", cancel: "DEL",
    action: "ACT", offer: "NEW", info: "---", future: "...",
    bonus_deadline: "SUB", fee_posting: "$AF", retention_call: "RTN",
    downgrade: "DWN", offer_expiring: "NEW",
  };

  // Live data
  const { user, query, model } = useUser();
  const { fullResponse, loading, error } = useRecommendations(user, query, { model });
  const liveReminders = fullResponse?.reminders || [];
  const wallet = fullResponse?.wallet_snapshot;

  // Synthesize reminder-like entries from wallet_snapshot when reminders list is empty
  const synthesized = [];
  if (wallet?.active_bonus_chases) {
    for (const b of wallet.active_bonus_chases) {
      synthesized.push({
        type: "bonus_deadline",
        title: `${b.card || 'Bonus'} Min Spend`,
        desc: `$${(b.spend_remaining || 0).toLocaleString()} remaining to earn signup bonus`,
        action: `Route spend to ${b.card}; avoid charging elsewhere`,
        savings: b.value ? `$${Math.round(b.value).toLocaleString()}` : null,
        days: b.days_left != null ? b.days_left : null,
        date: b.deadline || "",
        urgency: (b.days_left != null && b.days_left <= 30) ? "urgent" : "soon",
      });
    }
  }
  if (wallet?.upcoming_annual_fees) {
    for (const f of wallet.upcoming_annual_fees) {
      synthesized.push({
        type: "fee_posting",
        title: `${f.card || 'Card'} Annual Fee`,
        desc: `$${(f.fee || 0).toFixed(0)} fee posts on ${f.due_date}`,
        action: "Call retention, downgrade, or cancel before fee posts",
        savings: f.fee ? `$${Math.round(f.fee)}` : null,
        days: f.days_until != null ? f.days_until : null,
        date: f.due_date || "",
        urgency: (f.days_until != null && f.days_until <= 30) ? "urgent" : "upcoming",
      });
    }
  }

  // Transform backend reminders → UI shape
  const transformedLive = liveReminders.map((r) => ({
    type: r.type || r.reminder_type || "info",
    title: `${r.card_name || 'Card'} · ${(r.type || '').replace(/_/g, ' ')}`,
    desc: r.details || '',
    action: r.action || '',
    savings: r.potential_savings ? `$${Math.round(r.potential_savings)}` : null,
    days: r.days_left,
    date: r.deadline,
    urgency: r.urgency,
  }));

  const allLive = [...transformedLive, ...synthesized];
  // Sort: urgent first, then by days
  allLive.sort((a, b) => {
    const order = { urgent: 0, soon: 1, upcoming: 2, future: 3 };
    const oa = order[a.urgency] ?? 4;
    const ob = order[b.urgency] ?? 4;
    if (oa !== ob) return oa - ob;
    return (a.days ?? 999) - (b.days ?? 999);
  });

  const activeReminders = allLive.length > 0 ? allLive : cancelReminders;
  const isLive = allLive.length > 0;

  return (
    <div style={{ padding: "0 16px 24px", overflowY: "auto", height: "calc(100% - 52px)" }}>
      <div style={{ padding: "16px 0 14px", display: "flex", justifyContent: "space-between", alignItems: "flex-end" }}>
        <div>
          <div style={{ fontSize: 24, fontWeight: 700, color: T.text, fontFamily: fontMain, letterSpacing: "-0.03em" }}>Reminders</div>
          <div style={{ fontSize: 13, color: T.textTer, fontFamily: fontMain, marginTop: 2 }}>Deadlines, fees, cancellations, offers</div>
        </div>
        {loading && <div style={{ fontSize: 10, color: T.accent, fontFamily: fontMono }}>LOADING…</div>}
        {!loading && isLive && <div style={{ fontSize: 10, color: T.accent, fontFamily: fontMono }}>● LIVE</div>}
        {!loading && !isLive && !error && (
          <div style={{ fontSize: 10, color: T.textTer, fontFamily: fontMono, textAlign: 'right' }}>NO ALERTS<br/><span style={{opacity: 0.6}}>(demo below)</span></div>
        )}
        {error && <div style={{ fontSize: 10, color: T.red, fontFamily: fontMono }}>OFFLINE</div>}
      </div>

      {!loading && isLive && allLive.length === 0 && (
        <div style={{ padding: 20, textAlign: 'center', fontSize: 13, color: T.textTer, fontFamily: fontMain }}>
          No active reminders. Add cards with bonus deadlines or upcoming fees in your profile to see alerts here.
        </div>
      )}

      {activeReminders.map((r, i) => {
        const c = typeColors[r.type] || T.textTer;
        return (
          <div key={i} style={{ display: "flex", gap: 12, marginBottom: 4 }}>
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", width: 14 }}>
              <div style={{ width: 9, height: 9, borderRadius: "50%", background: c, flexShrink: 0 }}/>
              {i < activeReminders.length - 1 && <div style={{ width: 1, flex: 1, background: T.barTrack }}/>}
            </div>
            <Glass style={{ flex: 1, padding: "12px 14px", marginBottom: 6 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 3 }}>
                <div style={{ fontSize: 15, fontWeight: 700, color: T.text, fontFamily: fontMain }}>{r.title}</div>
                <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                  <div style={{ fontSize: 10, fontWeight: 700, color: c, fontFamily: fontMono, padding: "2px 6px", background: `${c}15`, borderRadius: 4, textTransform: "uppercase" }}>{typeIcons[r.type]}</div>
                  <div style={{ fontSize: 11, fontWeight: 600, color: c, fontFamily: fontMono, padding: "2px 8px", background: `${c}15`, borderRadius: 20 }}>{r.days <= 30 ? `${r.days}d` : r.date}</div>
                </div>
              </div>
              <div style={{ fontSize: 13, color: T.textSec, fontFamily: fontMain }}>{r.desc}</div>
              <div style={{ fontSize: 12, color: T.textSec, fontFamily: fontMain, marginTop: 6, padding: "6px 8px", background: T.shimmerSub, borderRadius: 6 }}>
                <span style={{ fontWeight: 600, color: T.textSec }}>Action:</span> {r.action}
              </div>
              {r.savings && (
                <div style={{ fontSize: 12, color: T.accent, fontFamily: fontMono, fontWeight: 600, marginTop: 4 }}>Value: {r.savings}</div>
              )}
            </Glass>
          </div>
        );
      })}
    </div>
  );
}

// ============ AGENT ============
function AgentScreen() {
  const T = useTheme();
  const [msgs, setMsgs] = useState([{ role: "a", text: "Hey Alex. I know your profile, cards, and the full decision tree. Ask me about your optimal path, cancellations, or any card." }]);
  const [input, setInput] = useState("");
  const [typing, setTyping] = useState(false);
  const [showS, setShowS] = useState(true);
  const send = (txt) => { const m = txt || input; if (!m.trim()) return; setMsgs(p => [...p, { role: "u", text: m }]); setInput(""); setTyping(true); setShowS(false); setTimeout(() => { setMsgs(p => [...p, { role: "a", text: chatR[m] || "In the full app, I'd check your profile, run the simulator, and give a personalized answer with constraint checks." }]); setTyping(false); }, 800); };
  return (
    <div style={{ display: "flex", flexDirection: "column", height: "calc(100% - 52px)" }}>
      <div style={{ flex: 1, overflowY: "auto", padding: "16px 16px 8px" }}>
        <div style={{ textAlign: "center", padding: "8px 0 16px" }}>
          <div style={{ fontSize: 30 }}>*</div>
          <div style={{ fontSize: 18, fontWeight: 700, color: T.text, fontFamily: fontMain }}>CardAgent</div>
          <div style={{ fontSize: 13, color: T.textTer, fontFamily: fontMain }}>AI advisor + simulator</div>
        </div>
        {msgs.map((m, i) => (
          <div key={i} style={{ display: "flex", justifyContent: m.role === "u" ? "flex-end" : "flex-start", marginBottom: 10 }}>
            <div style={{ maxWidth: "82%", padding: "12px 16px", borderRadius: 16, background: m.role === "u" ? T.chatUser : T.card, color: m.role === "u" ? T.chatUserText : T.textSec, fontSize: 15, fontFamily: fontMain, lineHeight: 1.6, whiteSpace: "pre-wrap", borderBottomRightRadius: m.role === "u" ? 4 : 16, borderBottomLeftRadius: m.role === "u" ? 16 : 4, border: m.role === "u" ? "none" : `1px solid ${T.cardBorder}`, fontWeight: m.role === "u" ? 600 : 400 }}>{m.text}</div>
          </div>
        ))}
        {typing && <div style={{ display: "flex", marginBottom: 10 }}><div style={{ padding: "12px 16px", borderRadius: 16, borderBottomLeftRadius: 4, background: T.card, border: `1px solid ${T.cardBorder}`, fontSize: 15, color: T.textTer, fontFamily: fontMain }}>...</div></div>}
        {showS && <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 4 }}>{Object.keys(chatR).map((q, i) => (
          <div key={i} onClick={() => send(q)} style={{ cursor: "pointer", padding: "8px 14px", borderRadius: 20, border: `1px solid ${T.cardBorder}`, fontSize: 13, color: T.textSec, fontFamily: fontMain, background: T.card }}>{q}</div>
        ))}</div>}
      </div>
      <div style={{ padding: "8px 16px 12px", borderTop: `1px solid ${T.cardBorder}` }}>
        <div style={{ display: "flex", gap: 8 }}>
          <input value={input} onChange={e => setInput(e.target.value)} onKeyDown={e => e.key === "Enter" && send()} placeholder="Ask about your cards..." style={{ flex: 1, padding: "12px 16px", borderRadius: 24, border: `1px solid ${T.cardBorder}`, fontSize: 15, fontFamily: fontMain, outline: "none", background: T.inputBg, color: T.text }}/>
          <div onClick={() => send()} style={{ cursor: "pointer", width: 42, height: 42, borderRadius: "50%", background: input.trim() ? T.accent : T.shimmerSub, display: "flex", alignItems: "center", justifyContent: "center" }}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke={input.trim() ? (T.bg === "#f8f7f4" ? "#fff" : T.bg) : T.textTer} strokeWidth="2"><line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/></svg>
          </div>
        </div>
      </div>
    </div>
  );
}

// ============ MAIN ============
export default function App() {
  const [tab, setTab] = useState("home");
  const [isDark, setIsDark] = useState(false);
  const { setUser, setQuery } = useUser();
  const T = isDark ? themes.dark : themes.light;

  const tabDefs = [
    { id: "home", label: "Home", d: "M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" },
    { id: "profile", label: "Profile", d: "M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2 M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z" },
    { id: "cards", label: "Cards", d: "M1 4h22v16H1z M1 10h22" },
    { id: "simulate", label: "Next Card", d: "M22 12h-4l-3 9L9 3l-3 9H2" },
    { id: "remind", label: "Remind", d: "M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9 M13.73 21a2 2 0 0 1-3.46 0" },
  ];

  const handleProfileSubmit = (newProfile, newQuery) => {
    // Force fresh LLM + simulator pass against the updated profile
    clearRecommendationCache();
    setUser(newProfile);
    setQuery(newQuery);
    setTab("cards");  // jump to recommendations tab
  };

  return (
    <ThemeCtx.Provider value={T}>
      <div style={{ display: "flex", justifyContent: "center", alignItems: "center", minHeight: "100vh", background: T.outerBg, fontFamily: fontMain, padding: "20px 0" }}>
        <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600;700&display=swap" rel="stylesheet"/>
        <link href="https://api.fontshare.com/v2/css?f[]=satoshi@400,500,600,700&display=swap" rel="stylesheet"/>
        <div style={{ width: 375, height: 740, background: T.bg, borderRadius: 40, boxShadow: T.phoneShadow, overflow: "hidden", display: "flex", flexDirection: "column", position: "relative" }}>
          <div style={{ height: 48, display: "flex", alignItems: "center", justifyContent: "space-between", padding: "0 24px", flexShrink: 0 }}>
            <div style={{ width: 100, height: 4, background: T.notch, borderRadius: 10 }}/>
            <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <div
                onClick={() => {
                  const raw = (() => { try { return localStorage.getItem('card-agent-user-profile'); } catch (_) { return null; } })();
                  let has = false;
                  try { const u = raw ? JSON.parse(raw) : null; has = !!(u && (u.name || Object.keys(u.monthly_spend || {}).length || (u.held_cards || []).length)); } catch (_) {}
                  if (has && !window.confirm('Walk through setup again? Your current profile will be loaded as the starting point.')) return;
                  if (typeof window !== 'undefined' && window.__cardAgentRestartOnboarding) window.__cardAgentRestartOnboarding();
                }}
                title="Walk through the guided setup again"
                style={{ cursor: "pointer", display: "flex", alignItems: "center", gap: 4, padding: "4px 10px", borderRadius: 20, background: T.shimmerSub, border: `1px solid ${T.cardBorder}` }}>
                <div style={{ fontSize: 13, lineHeight: 1 }}>↻</div>
                <div style={{ fontSize: 10, fontWeight: 700, color: T.textSec, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.06em" }}>Setup</div>
              </div>
              <ModelPicker T={T} compact />
              <div onClick={() => setIsDark(!isDark)} style={{ cursor: "pointer", display: "flex", alignItems: "center", gap: 6, padding: "4px 12px", borderRadius: 20, background: T.shimmerSub, border: `1px solid ${T.cardBorder}` }}>
                <div style={{ fontSize: 14 }}>{isDark ? "D" : "L"}</div>
                <div style={{ fontSize: 11, fontWeight: 600, color: T.textSec, fontFamily: fontMono, textTransform: "uppercase", letterSpacing: "0.06em" }}>{isDark ? "Dark" : "Light"}</div>
              </div>
            </div>
          </div>
          <div style={{ flex: 1, overflowY: "auto", overflowX: "hidden" }}>
            {tab === "home" && <Home setTab={setTab} />}
            {tab === "profile" && <ProfileForm theme={T} onSubmit={handleProfileSubmit} />}
            {tab === "simulate" && <NextCardScreen isDark={isDark} setTab={setTab} />}
            {tab === "today" && <Today isDark={isDark} />}
            {tab === "cards" && <CardsScreen setTab={setTab} />}
            {tab === "remind" && <RemindersScreen />}
          </div>
          <div style={{ height: 52, background: T.navBg, borderTop: `1px solid ${T.cardBorder}`, display: "flex", alignItems: "center", justifyContent: "space-around", flexShrink: 0 }}>
            {tabDefs.map(tb => (
              <div key={tb.id} onClick={() => setTab(tb.id)} style={{ cursor: "pointer", display: "flex", flexDirection: "column", alignItems: "center", gap: 3, padding: "4px 8px" }}>
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke={tab === tb.id ? T.accent : T.textTer} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                  {tb.d.split(" M").map((seg, si) => <path key={si} d={si === 0 ? seg : "M" + seg}/>)}
                </svg>
                <div style={{ fontSize: 9, fontWeight: tab === tb.id ? 600 : 400, color: tab === tb.id ? T.accent : T.textTer, fontFamily: fontMain }}>{tb.label}</div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </ThemeCtx.Provider>
  );
}
