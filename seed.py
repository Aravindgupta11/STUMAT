"""
Seed script for One_-day-_Batters.
Populates colleges, departments, subjects, demo accounts (admin + students),
REAL valid PDF study materials on disk, ratings, comments, bookmarks,
downloads, a pending approval queue, a sample report, and notifications.

Safe to re-run (idempotent).
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from argon2 import PasswordHasher

from db import UPLOAD_DIR, create_notification, get_conn, init_db, log_activity, new_id, utc_now

ph = PasswordHasher()


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_study_pdf(title: str, subtitle: str, meta_lines: list[str], sections: list[tuple[str, list[str]]]) -> bytes:
    """Create a clean, genuine PDF 1.4 document with Helvetica typography and accent bar."""
    def sanitize(s: str) -> str:
        return s.encode("ascii", "replace").decode("ascii")

    cmds: list[str] = []
    # Header navy banner
    cmds.append("0.059 0.090 0.165 rg")
    cmds.append("0 712 612 80 re f")
    # Purple accent strip
    cmds.append("0.486 0.227 0.929 rg")
    cmds.append("0 706 612 6 re f")

    # Brand label
    cmds.append("1 1 1 rg")
    cmds.append("BT /F2 10 Tf 48 762 Td (STUMAT  |  COMMUNITY STUDY MATERIAL) Tj ET")
    # Title
    cmds.append("BT /F2 17 Tf 48 738 Td (" + _pdf_escape(sanitize(title[:62])) + ") Tj ET")
    # Subtitle
    cmds.append("0.82 0.86 0.95 rg")
    cmds.append("BT /F1 10 Tf 48 720 Td (" + _pdf_escape(sanitize(subtitle[:92])) + ") Tj ET")

    # Metadata box
    y = 682
    cmds.append("0.945 0.955 0.980 rg")
    cmds.append("44 630 524 62 re f")
    cmds.append("0.39 0.40 0.95 RG 0.8 w 44 630 524 62 re S")
    cmds.append("0.118 0.161 0.231 rg")
    my = 672
    for mline in meta_lines[:3]:
        cmds.append(f"BT /F1 9.5 Tf 56 {my} Td ({_pdf_escape(sanitize(mline[:95]))}) Tj ET")
        my -= 15

    # Body sections
    y = 602
    for heading, bullets in sections:
        if y < 90:
            break
        cmds.append("0.118 0.227 0.541 rg")
        cmds.append(f"BT /F2 12.5 Tf 48 {y} Td ({_pdf_escape(sanitize(heading[:74]))}) Tj ET")
        y -= 6
        cmds.append("0.486 0.227 0.929 RG 1 w 48 " + str(y) + " m 260 " + str(y) + " l S")
        y -= 16
        cmds.append("0.15 0.18 0.25 rg")
        for b in bullets:
            if y < 70:
                break
            line_text = "- " + sanitize(b)
            # Wrap softly at ~88 chars
            words = line_text.split()
            curr = ""
            for w in words:
                if len(curr) + len(w) + 1 <= 88:
                    curr = (curr + " " + w).strip()
                else:
                    cmds.append(f"BT /F1 10 Tf 56 {y} Td ({_pdf_escape(curr)}) Tj ET")
                    y -= 14
                    curr = "  " + w
                    if y < 70:
                        break
            if curr and y >= 70:
                cmds.append(f"BT /F1 10 Tf 56 {y} Td ({_pdf_escape(curr)}) Tj ET")
                y -= 15
        y -= 8

    # Footer
    cmds.append("0.85 0.87 0.92 RG 0.5 w 48 52 m 564 52 l S")
    cmds.append("0.40 0.45 0.55 rg")
    cmds.append("BT /F1 8.5 Tf 48 36 Td (One Student Shares. Thousands of Students Learn.  |  STUMAT Educational Library) Tj ET")

    stream = "\n".join(cmds).encode("latin-1")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
        f"6 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def days_ago(n: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=n)).isoformat(timespec="seconds")


def run_seed():
    init_db()
    conn = get_conn()
    try:
        # Check if already seeded
        existing_admin = conn.execute(
            "SELECT id FROM profiles WHERE email = 'admin@onedaybatters.edu'"
        ).fetchone()
        if existing_admin:
            print("Database already seeded. Skipping duplicate inserts.")
            return

        now = utc_now()

        # 1. Departments
        departments = [
            ("CSE", "CSE", "Computer Science and Engineering"),
            ("ECE", "ECE", "Electronics and Communication Engineering"),
            ("EEE", "EEE", "Electrical and Electronics Engineering"),
            ("Mechanical Engineering", "ME", "Mechanical Engineering"),
            ("Civil Engineering", "CE", "Civil Engineering"),
            ("Information Technology", "IT", "Information Technology"),
            ("AI & ML", "AIML", "Artificial Intelligence and Machine Learning"),
            ("Data Science", "DS", "Data Science and Analytics"),
            ("Other", "OTH", "Other disciplines and interdisciplinary courses"),
        ]
        for name, code, desc in departments:
            conn.execute(
                "INSERT OR IGNORE INTO departments (id, name, code, description, is_active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
                (new_id(), name, code, desc, now),
            )

        # 2. Colleges
        colleges = [
            ("Aditya Engineering College", "AEC", "Surampalem", "Andhra Pradesh"),
            ("NIT Trichy", "NITT", "Tiruchirappalli", "Tamil Nadu"),
            ("JNTU Hyderabad", "JNTUH", "Hyderabad", "Telangana"),
            ("VIT Vellore", "VIT", "Vellore", "Tamil Nadu"),
            ("IIIT Hyderabad", "IIITH", "Hyderabad", "Telangana"),
            ("PSG College of Technology", "PSG", "Coimbatore", "Tamil Nadu"),
            ("RV College of Engineering", "RVCE", "Bengaluru", "Karnataka"),
            ("SRM Institute of Science and Technology", "SRM", "Chennai", "Tamil Nadu"),
        ]
        for name, code, city, state in colleges:
            conn.execute(
                "INSERT OR IGNORE INTO colleges (id, name, code, city, state, is_active, created_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
                (new_id(), name, code, city, state, now),
            )

        # 3. Subjects
        subjects = [
            ("Data Structures & Algorithms", "CS201", "CSE", "Semester 3"),
            ("Operating Systems", "CS301", "CSE", "Semester 5"),
            ("Database Management Systems", "CS302", "CSE", "Semester 5"),
            ("Computer Networks", "CS304", "CSE", "Semester 6"),
            ("Digital Electronics", "EC202", "ECE", "Semester 3"),
            ("Signals and Systems", "EC204", "ECE", "Semester 4"),
            ("VLSI Design", "EC401", "ECE", "Semester 7"),
            ("Power Systems", "EE301", "EEE", "Semester 5"),
            ("Control Systems", "EE204", "EEE", "Semester 4"),
            ("Thermodynamics", "ME201", "Mechanical Engineering", "Semester 3"),
            ("Structural Analysis", "CE301", "Civil Engineering", "Semester 5"),
            ("Web Technologies", "IT302", "Information Technology", "Semester 5"),
            ("Machine Learning", "AI301", "AI & ML", "Semester 5"),
            ("Statistical Foundations", "DS201", "Data Science", "Semester 3"),
        ]
        for name, code, dept, sem in subjects:
            conn.execute(
                "INSERT OR IGNORE INTO subjects (id, name, code, department_name, semester, is_active, created_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
                (new_id(), name, code, dept, sem, now),
            )

        # 4. Users (Admin + Students)
        admin_id = new_id()
        users = [
            (admin_id, "Platform Administrator", "admin@onedaybatters.edu", "Admin@12345",
             "Aditya Engineering College", "CSE", "4th Year", "#991b1b",
             "Platform moderator curating verified study notes across colleges.", "Operating Systems, DBMS"),
            (new_id(), "Aarav Sharma", "aarav@aec.edu", "Student@123",
             "Aditya Engineering College", "CSE", "3rd Year", "#dc2626",
             "Passionate about algorithms, systems design, and helping juniors ace exams.", "Data Structures & Algorithms, Operating Systems"),
            (new_id(), "Ananya Nair", "ananya@nitt.edu", "Student@123",
             "NIT Trichy", "ECE", "2nd Year", "#b91c1c",
             "Sharing clean digital electronics and signal processing notes.", "Digital Electronics, Signals and Systems"),
            (new_id(), "Rohan Reddy", "rohan@jntuh.edu", "Student@123",
             "JNTU Hyderabad", "AI & ML", "3rd Year", "#e11d48",
             "ML enthusiast publishing exam-oriented guides and question banks.", "Machine Learning, Data Structures & Algorithms"),
            (new_id(), "Priya Menon", "priya@vit.edu", "Student@123",
             "VIT Vellore", "EEE", "3rd Year", "#7f1d1d",
             "Love breaking down power systems and control theory visually.", "Power Systems, Control Systems"),
        ]
        for uid, name, email, pw, college, branch, year, color, bio, favs in users:
            conn.execute(
                """
                INSERT INTO profiles (id, full_name, email, password_hash, college_name, branch, year_of_study,
                                      bio, favorite_subjects, avatar_color, email_verified, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?, ?)
                """,
                (uid, name, email, ph.hash(pw), college, branch, year, bio, favs, color, days_ago(30), now),
            )

        conn.execute(
            "INSERT INTO admin_roles (id, user_id, role, assigned_by, created_at) VALUES (?, ?, 'super_admin', ?, ?)",
            (new_id(), admin_id, admin_id, days_ago(30)),
        )

        aarav_id, ananya_id, rohan_id, priya_id = users[1][0], users[2][0], users[3][0], users[4][0]

        # 5. Real PDF Study Materials
        sample_materials = [
            {
                "user": aarav_id, "name": "Aarav Sharma", "college": "Aditya Engineering College",
                "branch": "CSE", "year": "3rd Year", "subject": "Data Structures & Algorithms",
                "code": "CS201", "sem": "Semester 3", "unit": "Unit 1",
                "type": "Class Notes", "title": "Complete Arrays, Linked Lists & Complexity Notes",
                "desc": "Concise revision notes covering asymptotic notation, singly/doubly linked lists, and common interview & exam problems.",
                "status": "approved", "age": 1, "downloads": 42, "filename": "DSA_Unit1_Notes.pdf",
                "sections": [
                    ("1. Asymptotic Analysis & Time Complexity", [
                        "Big-O gives the upper bound (worst-case), Omega gives lower bound, Theta gives tight bound.",
                        "Common growth order: O(1) < O(log n) < O(n) < O(n log n) < O(n^2) < O(2^n).",
                        "Master Theorem: T(n) = aT(n/b) + f(n) solves divide-and-conquer recurrences.",
                    ]),
                    ("2. Arrays vs Linked Lists", [
                        "Arrays offer O(1) random access and cache locality, but O(n) mid-array insert/delete.",
                        "Linked lists support O(1) insert/delete at head/known node, O(n) traversal.",
                        "Fast & slow pointer (Floyd's algorithm) detects cycles in O(n) time and O(1) space.",
                    ]),
                    ("3. Expected Exam Questions", [
                        "Explain sparse matrix representation using triplet form with example.",
                        "Write an algorithm to reverse a singly linked list iteratively and recursively.",
                    ]),
                ],
            },
            {
                "user": ananya_id, "name": "Ananya Nair", "college": "NIT Trichy",
                "branch": "ECE", "year": "2nd Year", "subject": "Digital Electronics",
                "code": "EC202", "sem": "Semester 3", "unit": "Unit 2",
                "type": "Class Notes", "title": "Karnaugh Maps & Combinational Logic Circuits",
                "desc": "Step-by-step K-map minimization (3 & 4 variables), don't-care conditions, adders, multiplexers, and decoders.",
                "status": "approved", "age": 2, "downloads": 58, "filename": "Digital_Electronics_Unit2_KMap.pdf",
                "sections": [
                    ("1. Boolean Minimization Using K-Maps", [
                        "Always group adjacent 1s in powers of 2 (1, 2, 4, 8, 16) using Gray code order.",
                        "Treat don't-care (X) cells as 1 only when they help form larger prime implicants.",
                        "SOP groups 1s for minterms; POS groups 0s for maxterms.",
                    ]),
                    ("2. Combinational Building Blocks", [
                        "Half Adder: Sum = A XOR B, Carry = A.B. Full Adder chains two half adders + OR gate.",
                        "4:1 Multiplexer implements any 3-variable Boolean function using Shannon expansion.",
                        "Priority Encoders resolve simultaneous active inputs by outputting highest index.",
                    ]),
                    ("3. Quick Practice Problems", [
                        "Minimize F(A,B,C,D) = Sum m(0,1,2,5,8,9,10) + d(4,6).",
                        "Design a 4-bit BCD to Excess-3 code converter.",
                    ]),
                ],
            },
            {
                "user": aarav_id, "name": "Aarav Sharma", "college": "Aditya Engineering College",
                "branch": "CSE", "year": "3rd Year", "subject": "Operating Systems",
                "code": "CS301", "sem": "Semester 5", "unit": "Unit 3",
                "type": "Important Questions", "title": "OS Process Synchronization & Deadlocks Q-Bank",
                "desc": "Top 25 university exam questions covering semaphores, Producer-Consumer, Dining Philosophers, and Banker's algorithm.",
                "status": "approved", "age": 3, "downloads": 74, "filename": "OS_Unit3_Important_Questions.pdf",
                "sections": [
                    ("1. Critical Section & Semaphores", [
                        "Three requirements: Mutual Exclusion, Progress, and Bounded Waiting.",
                        "Binary semaphore acts as a mutex lock; counting semaphore tracks available instances.",
                        "Explain priority inversion and how priority inheritance resolves it.",
                    ]),
                    ("2. Deadlock Handling", [
                        "Four Coffman conditions: Mutual Exclusion, Hold & Wait, No Preemption, Circular Wait.",
                        "Banker's Algorithm checks for a safe sequence before granting a resource request.",
                        "Compare deadlock prevention, avoidance, detection, and recovery strategies.",
                    ]),
                ],
            },
            {
                "user": rohan_id, "name": "Rohan Reddy", "college": "JNTU Hyderabad",
                "branch": "AI & ML", "year": "3rd Year", "subject": "Machine Learning",
                "code": "AI301", "sem": "Semester 5", "unit": "Unit 4",
                "type": "Study Guides", "title": "Decision Trees, Random Forests & Boosting Exam Guide",
                "desc": "Clear visual breakdown of Gini impurity, entropy, information gain, bagging vs boosting, and XGBoost intuition.",
                "status": "approved", "age": 4, "downloads": 61, "filename": "ML_Unit4_Ensemble_Guide.pdf",
                "sections": [
                    ("1. Splitting Criteria", [
                        "Entropy H(S) = -sum(p_i * log2(p_i)); measures node impurity.",
                        "Gini Impurity G = 1 - sum(p_i^2); faster than entropy because no log computation.",
                        "Information Gain chooses the feature producing the greatest purity improvement.",
                    ]),
                    ("2. Bagging vs Boosting", [
                        "Random Forest trains independent trees on bootstrapped samples to reduce variance.",
                        "AdaBoost and Gradient Boosting train sequential learners focused on residual errors.",
                        "Prevent overfitting using max_depth, min_samples_leaf, and cost-complexity pruning.",
                    ]),
                ],
            },
            {
                "user": priya_id, "name": "Priya Menon", "college": "VIT Vellore",
                "branch": "EEE", "year": "3rd Year", "subject": "Power Systems",
                "code": "EE301", "sem": "Semester 5", "unit": "Unit 2",
                "type": "Previous Question Papers", "title": "Transmission Line Parameters Past Papers (2023-2025)",
                "desc": "Compiled semester examination questions with marking schemes on inductance, capacitance, and ABCD constants.",
                "status": "approved", "age": 5, "downloads": 39, "filename": "Power_Systems_Past_Papers.pdf",
                "sections": [
                    ("1. Part A — Short Questions (2 Marks Each)", [
                        "Define Geometric Mean Distance (GMD) and Geometric Mean Radius (GMR).",
                        "State the significance of transposition in overhead transmission lines.",
                        "What is Ferranti effect and under what load condition does it occur?",
                    ]),
                    ("2. Part B — Long Analytical Questions (10 Marks)", [
                        "Derive the ABCD parameters for a nominal-T medium transmission line model.",
                        "Calculate voltage regulation and efficiency for a 3-phase 220 kV line at 0.85 pf lag.",
                    ]),
                ],
            },
            {
                "user": aarav_id, "name": "Aarav Sharma", "college": "Aditya Engineering College",
                "branch": "CSE", "year": "3rd Year", "subject": "Database Management Systems",
                "code": "CS302", "sem": "Semester 5", "unit": "Unit 3",
                "type": "Class Notes", "title": "Normalization (1NF to BCNF) Solved Examples",
                "desc": "Practical walkthrough of functional dependencies, candidate keys, canonical cover, and lossless-join decomposition.",
                "status": "approved", "age": 6, "downloads": 89, "filename": "DBMS_Normalization_Notes.pdf",
                "sections": [
                    ("1. Normal Forms Summary", [
                        "1NF: Atomic attribute values; no repeating groups.",
                        "2NF: In 1NF with no partial dependency on a composite candidate key.",
                        "3NF: In 2NF with no transitive dependency of non-prime attributes.",
                        "BCNF: For every non-trivial FD X -> Y, X must be a superkey.",
                    ]),
                    ("2. Decomposition Properties", [
                        "Lossless join ensures no spurious tuples when relations are rejoined.",
                        "Dependency preservation lets DBMS enforce FDs without expensive joins.",
                    ]),
                ],
            },
            {
                "user": ananya_id, "name": "Ananya Nair", "college": "NIT Trichy",
                "branch": "ECE", "year": "2nd Year", "subject": "Signals and Systems",
                "code": "EC204", "sem": "Semester 4", "unit": "Unit 5",
                "type": "Study Guides", "title": "Laplace & Z-Transform Formula Cheat Sheet",
                "desc": "One-page last-minute exam sheet with transform pairs, Region of Convergence (ROC) rules, and stability checks.",
                "status": "approved", "age": 7, "downloads": 51, "filename": "Signals_Laplace_Z_Cheatsheet.pdf",
                "sections": [
                    ("1. Key Transform Pairs", [
                        "Unit impulse delta(t) <-> 1 (ROC: entire s-plane).",
                        "u(t) <-> 1/s (ROC: Re(s) > 0).",
                        "e^(-at) u(t) <-> 1/(s+a) (ROC: Re(s) > -a).",
                    ]),
                    ("2. Stability Criteria", [
                        "Continuous-time causal LTI system is BIBO stable iff all poles lie in left half-plane.",
                        "Discrete-time causal LTI system is stable iff all poles lie strictly inside unit circle.",
                    ]),
                ],
            },
            {
                "user": rohan_id, "name": "Rohan Reddy", "college": "JNTU Hyderabad",
                "branch": "Data Science", "year": "2nd Year", "subject": "Statistical Foundations",
                "code": "DS201", "sem": "Semester 3", "unit": "Unit 2",
                "type": "Assignments", "title": "Hypothesis Testing & p-Value Solved Assignment",
                "desc": "Fully worked z-test, t-test, chi-square goodness of fit, and ANOVA problems with Python intuition.",
                "status": "approved", "age": 8, "downloads": 33, "filename": "Stats_Hypothesis_Testing.pdf",
                "sections": [
                    ("1. Testing Framework", [
                        "Formulate H0 (null) and H1 (alternative) before examining test statistic.",
                        "Type I error (alpha): rejecting true H0. Type II error (beta): failing to reject false H0.",
                        "Reject H0 when p-value < significance level alpha (typically 0.05).",
                    ]),
                    ("2. Choosing the Right Test", [
                        "Use z-test when population variance is known or n >= 30.",
                        "Use t-test for small samples with unknown population variance.",
                    ]),
                ],
            },
            {
                "user": priya_id, "name": "Priya Menon", "college": "VIT Vellore",
                "branch": "EEE", "year": "2nd Year", "subject": "Control Systems",
                "code": "EE204", "sem": "Semester 4", "unit": "Unit 4",
                "type": "Laboratory Materials", "title": "Bode Plot & Root Locus MATLAB Lab Manual",
                "desc": "Lab experiments covering transfer functions, gain/phase margins, step response specs, and lead-lag compensators.",
                "status": "approved", "age": 9, "downloads": 47, "filename": "Control_Systems_Lab_Manual.pdf",
                "sections": [
                    ("1. Stability Margins", [
                        "Gain Margin (GM): reciprocal of magnitude at phase crossover frequency (-180 deg).",
                        "Phase Margin (PM): 180 deg + phase at gain crossover frequency (0 dB).",
                        "System is closed-loop stable when both GM > 0 dB and PM > 0 deg.",
                    ]),
                    ("2. MATLAB Commands", [
                        "tf(num, den), step(G), rlocus(G), bode(G), margin(G), feedback(G, H).",
                    ]),
                ],
            },
            {
                "user": aarav_id, "name": "Aarav Sharma", "college": "Aditya Engineering College",
                "branch": "Information Technology", "year": "3rd Year", "subject": "Web Technologies",
                "code": "IT302", "sem": "Semester 5", "unit": "All Units",
                "type": "Previous Question Papers", "title": "Web Technologies Full Syllabus Model Papers",
                "desc": "Three complete end-semester model papers spanning HTML5, CSS3, JavaScript DOM, REST APIs, and security basics.",
                "status": "approved", "age": 10, "downloads": 65, "filename": "Web_Tech_Model_Papers.pdf",
                "sections": [
                    ("1. Topics Covered", [
                        "Semantic HTML5, responsive flexbox/grid layouts, and accessibility landmarks.",
                        "Async/await, Fetch API, event delegation, and local/session storage.",
                        "OWASP basics: XSS escaping, CSRF protection, parameterized SQL queries.",
                    ]),
                ],
            },
            {
                "user": rohan_id, "name": "Rohan Reddy", "college": "JNTU Hyderabad",
                "branch": "Mechanical Engineering", "year": "2nd Year", "subject": "Thermodynamics",
                "code": "ME201", "sem": "Semester 3", "unit": "Unit 1",
                "type": "Study Guides", "title": "First Law & Energy Balance Quick Reference",
                "desc": "Exam summary of closed vs open systems, enthalpy, polytropic processes, and steady-flow energy equation.",
                "status": "approved", "age": 11, "downloads": 29, "filename": "Thermodynamics_Unit1_Guide.pdf",
                "sections": [
                    ("1. Key Equations", [
                        "Closed system: dQ = dU + dW.",
                        "Steady-flow energy equation: h1 + V1^2/2 + gz1 + q = h2 + V2^2/2 + gz2 + w.",
                        "Polytropic work: W = (P1V1 - P2V2) / (n - 1) for n != 1.",
                    ]),
                ],
            },
            # Pending items for Admin Approval Queue demonstration
            {
                "user": ananya_id, "name": "Ananya Nair", "college": "NIT Trichy",
                "branch": "ECE", "year": "4th Year", "subject": "VLSI Design",
                "code": "EC401", "sem": "Semester 7", "unit": "Unit 1",
                "type": "Class Notes", "title": "CMOS Inverter Delay & Stick Diagrams Notes",
                "desc": "Freshly uploaded notes on NMOS/PMOS sizing, Elmore delay model, and Euler path layout planning.",
                "status": "pending", "age": 0, "downloads": 0, "filename": "VLSI_Unit1_CMOS_Notes.pdf",
                "sections": [
                    ("1. CMOS Inverter Characteristics", [
                        "Noise margins NM_H and NM_L depend on beta_n / beta_p ratio.",
                        "Dynamic power P_dyn = alpha * C_L * V_DD^2 * f.",
                    ]),
                ],
            },
            {
                "user": priya_id, "name": "Priya Menon", "college": "VIT Vellore",
                "branch": "Civil Engineering", "year": "3rd Year", "subject": "Structural Analysis",
                "code": "CE301", "sem": "Semester 5", "unit": "Unit 3",
                "type": "Important Questions", "title": "Moment Distribution & Slope Deflection Q-Bank",
                "desc": "Selected solved problems for mid-semester exam preparation on continuous beams and portal frames.",
                "status": "pending", "age": 0, "downloads": 0, "filename": "Structural_Analysis_QBank.pdf",
                "sections": [
                    ("1. Core Steps", [
                        "Compute fixed-end moments for each span before distributing unbalanced joints.",
                        "Carry-over factor for far-end fixed beam is +0.5.",
                    ]),
                ],
            },
            # Rejected sample so My Uploads displays all approval statuses
            {
                "user": aarav_id, "name": "Aarav Sharma", "college": "Aditya Engineering College",
                "branch": "CSE", "year": "3rd Year", "subject": "Computer Networks",
                "code": "CS304", "sem": "Semester 6", "unit": "Unit 2",
                "type": "PPT Presentations", "title": "Subnetting Rough Draft Slides",
                "desc": "Draft slides on CIDR and VLSM subnetting (needs clearer diagram labels before re-submission).",
                "status": "rejected", "reason": "Some pages appear incomplete. Please upload the finalized version with worked VLSM examples.",
                "age": 4, "downloads": 0, "filename": "CN_Subnetting_Draft.pdf",
                "sections": [
                    ("1. Draft Outline", ["IPv4 addressing classes, CIDR prefix notation, and subnet masks."]),
                ],
            },
        ]

        mat_ids = []
        cur_year = datetime.now().year
        for item in sample_materials:
            mid = new_id()
            mat_ids.append((mid, item))
            rel = f"{item['user']}/{mid}.pdf"
            abs_path = UPLOAD_DIR / rel
            abs_path.parent.mkdir(parents=True, exist_ok=True)
            pdf_bytes = build_study_pdf(
                item["title"],
                f"{item['subject']} ({item['code']})  |  {item['unit']}  |  {item['type']}",
                [
                    f"Contributor: {item['name']} ({item['year']}, {item['branch']})",
                    f"Institution: {item['college']}  |  Semester: {item['sem']}  |  Year: {cur_year}",
                    f"Summary: {item['desc']}",
                ],
                item["sections"],
            )
            abs_path.write_bytes(pdf_bytes)

            created = days_ago(item["age"])
            reviewed_by = admin_id if item["status"] != "pending" else None
            reviewed_at = created if item["status"] != "pending" else None

            conn.execute(
                """
                INSERT INTO materials (
                    id, user_id, student_name, college_name, branch, year_of_study,
                    subject_name, subject_code, semester, unit_number, material_type,
                    material_title, description, upload_year, file_path, file_name,
                    file_size, mime_type, approval_status, rejection_reason,
                    reviewed_by, reviewed_at, download_count, view_count, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'application/pdf', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mid, item["user"], item["name"], item["college"], item["branch"], item["year"],
                    item["subject"], item["code"], item["sem"], item["unit"], item["type"],
                    item["title"], item["desc"], cur_year, rel, item["filename"],
                    len(pdf_bytes), item["status"], item.get("reason", ""),
                    reviewed_by, reviewed_at, item["downloads"], item["downloads"] * 2 + 12,
                    created, created,
                ),
            )

        # 6. Bookmarks, Ratings, Comments, Sample Report, Notifications, Activity Logs
        approved_mids = [m for m in mat_ids if m[1]["status"] == "approved"]
        for idx, (mid, item) in enumerate(approved_mids[:6]):
            rater = [ananya_id, rohan_id, priya_id, aarav_id][idx % 4]
            score = 5 if idx % 2 == 0 else 4
            conn.execute(
                "INSERT OR IGNORE INTO ratings (id, material_id, user_id, score, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (new_id(), mid, rater, score, days_ago(1), days_ago(1)),
            )
            rater2 = [priya_id, aarav_id, ananya_id, rohan_id][idx % 4]
            conn.execute(
                "INSERT OR IGNORE INTO ratings (id, material_id, user_id, score, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (new_id(), mid, rater2, 5 if idx % 3 != 0 else 4, days_ago(1), days_ago(1)),
            )

        # Bookmarks for Aarav
        for mid, _ in approved_mids[1:4]:
            conn.execute(
                "INSERT OR IGNORE INTO bookmarks (id, user_id, material_id, created_at) VALUES (?, ?, ?, ?)",
                (new_id(), aarav_id, mid, days_ago(1)),
            )

        # Helpful comments
        comment_samples = [
            (approved_mids[0][0], ananya_id, "Super clear explanation of Master Theorem! Helped me revise in 20 minutes before my internal exam."),
            (approved_mids[1][0], aarav_id, "The K-map grouping rules saved me from making silly Gray code mistakes. Thank you!"),
            (approved_mids[2][0], rohan_id, "Great question bank. Banker's algorithm example was especially useful."),
            (approved_mids[5][0], priya_id, "Best normalization summary I have found across colleges — 3NF vs BCNF finally clicked."),
        ]
        for mid, uid, text in comment_samples:
            conn.execute(
                "INSERT INTO comments (id, material_id, user_id, content, helpful_count, created_at, updated_at) VALUES (?, ?, ?, ?, 3, ?, ?)",
                (new_id(), mid, uid, text, days_ago(1), days_ago(1)),
            )

        # One sample open report for admin moderation demo
        conn.execute(
            "INSERT INTO reports (id, material_id, reporter_id, reason, details, status, created_at) VALUES (?, ?, ?, ?, ?, 'open', ?)",
            (new_id(), approved_mids[7][0], ananya_id, "Incomplete content", "Please verify if question 4 has the final chi-square table value included.", days_ago(1)),
        )

        # Seed notifications
        create_notification(
            conn, aarav_id, "approved",
            "Material Approved!",
            "Your DBMS Normalization notes are now live in the library.",
            f"#/material/{approved_mids[5][0]}",
        )
        create_notification(
            conn, aarav_id, "rejected",
            "Material Needs Revision",
            "Your draft \"Subnetting Rough Draft Slides\" needs worked VLSM examples before approval.",
            "#/my-uploads",
        )
        create_notification(
            conn, admin_id, "admin",
            "2 Materials Pending Review",
            "VLSI Design and Structural Analysis submissions are waiting in the approval queue.",
            "#/admin?tab=pending",
        )

        log_activity(conn, admin_id, "Platform Administrator", "seed", "system", "", "Initialized One_-day-_Batters catalog and sample materials")
        log_activity(conn, ananya_id, "Ananya Nair", "upload", "material", mat_ids[11][0], "Uploaded \"CMOS Inverter Delay & Stick Diagrams Notes\" for approval")
        log_activity(conn, priya_id, "Priya Menon", "upload", "material", mat_ids[12][0], "Uploaded \"Moment Distribution & Slope Deflection Q-Bank\" for approval")

        conn.commit()
        print("========================================================")
        print("  STUMAT Seed Complete!")
        print("  Demo Admin:   admin@onedaybatters.edu  /  Admin@12345")
        print("  Demo Student: aarav@aec.edu             /  Student@123")
        print(f"  Materials created: {len(sample_materials)} (11 approved, 2 pending, 1 rejected)")
        print("========================================================")
    finally:
        conn.close()


if __name__ == "__main__":
    run_seed()
