/**
 * EntityExtractor.ts
 * Extracts hiring information from HR messages.
 *
 * Phase 2.6:
 * - Role matching now tolerates plural forms ("AI Engineers" -> "AI Engineer")
 *   and covers additional common engineering roles.
 * - Openings lookahead is broadened so "We need 20 AI Engineers" is captured.
 * The HiringEntities interface is unchanged, so existing consumers stay intact.
 */

export interface HiringEntities {
  role: string | null;
  openings: number | null;
  location: string | null;
  experience: string | null;
  cgpa: string | null;
  workMode: string | null;
  education: string | null;
  skills: string[];
}

/** Canonical role names (singular) that the extractor normalizes to. */
const ROLE_ALIASES: Record<string, string> = {
  "ai engineer": "AI Engineer",
  "ai engineers": "AI Engineer",
  "ml engineer": "ML Engineer",
  "ml engineers": "ML Engineer",
  "machine learning engineer": "ML Engineer",
  "machine learning engineers": "ML Engineer",
  "data scientist": "Data Scientist",
  "data scientists": "Data Scientist",
  "data engineer": "Data Engineer",
  "data engineers": "Data Engineer",
  "java developer": "Java Developer",
  "java developers": "Java Developer",
  "python developer": "Python Developer",
  "python developers": "Python Developer",
  "frontend developer": "Frontend Developer",
  "frontend developers": "Frontend Developer",
  "front end developer": "Frontend Developer",
  "front end developers": "Frontend Developer",
  "backend developer": "Backend Developer",
  "backend developers": "Backend Developer",
  "back end developer": "Backend Developer",
  "back end developers": "Backend Developer",
  "full stack developer": "Full Stack Developer",
  "full stack developers": "Full Stack Developer",
  "fullstack developer": "Full Stack Developer",
  "fullstack developers": "Full Stack Developer",
  "react developer": "React Developer",
  "react developers": "React Developer",
  "node developer": "Node Developer",
  "node developers": "Node Developer",
  "nodejs developer": "Node Developer",
  "nodejs developers": "Node Developer",
  "devops engineer": "DevOps Engineer",
  "devops engineers": "DevOps Engineer",
  "cyber security engineer": "Cyber Security Engineer",
  "cyber security engineers": "Cyber Security Engineer",
  "security engineer": "Cyber Security Engineer",
  "security engineers": "Cyber Security Engineer",
  "software engineer": "Software Engineer",
  "software engineers": "Software Engineer",
  "product manager": "Product Manager",
  "product managers": "Product Manager",
  "product designer": "Product Designer",
  "product designers": "Product Designer",
  "ux designer": "UX Designer",
  "ux designers": "UX Designer",
  "ui designer": "UI Designer",
  "ui designers": "UI Designer",
  "qa engineer": "QA Engineer",
  "qa engineers": "QA Engineer",
  "quality assurance engineer": "QA Engineer",
  "quality assurance engineers": "QA Engineer",
  "technical writer": "Technical Writer",
  "technical writers": "Technical Writer",
  "database administrator": "Database Administrator",
  "database administrators": "Database Administrator",
  "cloud engineer": "Cloud Engineer",
  "cloud engineers": "Cloud Engineer",
  "site reliability engineer": "Site Reliability Engineer",
  "site reliability engineers": "Site Reliability Engineer",
  "mobile developer": "Mobile Developer",
  "mobile developers": "Mobile Developer",
  "ios developer": "iOS Developer",
  "ios developers": "iOS Developer",
  "android developer": "Android Developer",
  "android developers": "Android Developer",
};

/** Sorted by length (desc) so longer, more specific roles match first. */
const ROLE_KEYS = Object.keys(ROLE_ALIASES).sort((a, b) => b.length - a.length);

/** Built-in case-insensitive role matcher. */
const ROLE_PATTERN = new RegExp(
  `\\b(${ROLE_KEYS.map((k) => k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})\\b`,
  "i"
);

const LOCATION_REGEX =
  /\b(Bangalore|Bengaluru|Hyderabad|Chennai|Mumbai|Pune|Delhi|Noida|Gurgaon|Gurugram|Kolkata|Remote)\b/i;

const EXPERIENCE_REGEX =
  /(\d+)\s*(year|years|yr|yrs|month|months)/i;

/** Matches "cgpa 7.5", "CGPA of 8", "7.5 CGPA", "CGPA: 8.0". */
const CGPA_REGEX =
  /(?:\bcgpa\b[^\d]*(\d+(?:\.\d+)?)|\b(\d+(?:\.\d+)?)[^\d]*\bcgpa\b)/i;

const WORKMODE_REGEX =
  /\b(remote|hybrid|onsite)\b/i;

const SKILL_REGEX =
  /\b(Python|HTML|CSS|Java|JavaScript|TypeScript|React|C\+\+|C#|Ruby|PHP|SQL|Shell|Go|Rust)\b/i;

const EDUCATION_REGEX =
  /\b(B\.?Tech|M\.?Tech|M\.?S\.?|Ph\.?D\.?|B\.?Sc|B\.?A\.?|M\.?A\.?|MCA)\b/i;

const NUMBER_WORDS: Record<string, number> = {
  one: 1,
  two: 2,
  three: 3,
  four: 4,
  five: 5,
  six: 6,
  seven: 7,
  eight: 8,
  nine: 9,
  ten: 10,
  eleven: 11,
  twelve: 12,
  thirteen: 13,
  fourteen: 14,
  fifteen: 15,
  sixteen: 16,
  seventeen: 17,
  eighteen: 18,
  nineteen: 19,
  twenty: 20,
};

const COUNT_PATTERN =
  "(?:\\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)";

const OPENINGS_REGEX =
  new RegExp(`\\b(${COUNT_PATTERN})\\b(?=.*(developer|engineer|scientist|candidate|opening|openings|role|position|hire|hiring))`, "i");

export function parseCount(value: string): number | null {
  const normalized = value.trim().toLowerCase();
  if (Object.prototype.hasOwnProperty.call(NUMBER_WORDS, normalized)) {
    return NUMBER_WORDS[normalized];
  }

  const numericValue = Number(normalized);
  return Number.isInteger(numericValue) && numericValue > 0 ? numericValue : null;
}

/**
 * Extracts hiring entities from a natural-language HR message.
 * @param message - The raw input string.
 */
export function extractEntities(message: string): HiringEntities {
  const text = message.trim();

  // Role (plural-tolerant, canonicalized)
  const roleMatch = text.match(ROLE_PATTERN);
  const role =
    (roleMatch && ROLE_ALIASES[roleMatch[0].toLowerCase()]) || null;

  const location = text.match(LOCATION_REGEX)?.[0] ?? null;

  const experience = text.match(EXPERIENCE_REGEX)?.[0] ?? null;

  const cgpaMatch = text.match(CGPA_REGEX);
  const cgpa = cgpaMatch
    ? cgpaMatch[1] ?? cgpaMatch[2] ?? null
    : null;

  const workMode = text.match(WORKMODE_REGEX)?.[0] ?? null;

  // Extract skills using SKILL_REGEX — captures skill terms from user messages.
  const skillMatches = text.match(SKILL_REGEX);
  const skills: string[] = skillMatches
    ? [...new Set(skillMatches.map((m) => m.toLowerCase()))]
    : [];

  // Extract education using EDUCATION_REGEX — captures degree names.
  const educationMatch = text.match(EDUCATION_REGEX);
  const education = educationMatch?.[0] ?? null;

  let openings: number | null = null;

  const openingMatch = text.match(OPENINGS_REGEX);
  if (openingMatch) {
    openings = parseCount(openingMatch[1]);
  }

  return {
    role,
    openings,
    location,
    experience,
    cgpa,
    workMode,
    education,
    skills,
  };
}

