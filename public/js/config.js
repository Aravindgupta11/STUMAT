/**
 * Public Frontend Configuration — STUMAT
 * SECURITY: NEVER put Supabase service_role keys or private API secrets in this file.
 */
window.ODB_CONFIG = {
  appName: 'STUMAT',
  tagline: 'Learn Together. Share Knowledge. Grow Together.',
  mission: 'One Student Shares. Thousands of Students Learn.',
  maxUploadMB: 25,
  allowedExtensions: ['.pdf', '.doc', '.docx', '.ppt', '.pptx'],
  // Optional Supabase connection (leave empty to use the built-in local Python full-stack backend)
  supabaseUrl: '',
  supabaseAnonKey: '',
  branches: [
    'CSE',
    'ECE',
    'EEE',
    'Mechanical Engineering',
    'Civil Engineering',
    'Information Technology',
    'AI & ML',
    'Data Science',
    'Other',
  ],
  years: ['1st Year', '2nd Year', '3rd Year', '4th Year', 'Other'],
  semesters: [
    'Semester 1', 'Semester 2', 'Semester 3', 'Semester 4',
    'Semester 5', 'Semester 6', 'Semester 7', 'Semester 8',
  ],
  units: ['Unit 1', 'Unit 2', 'Unit 3', 'Unit 4', 'Unit 5', 'All Units', 'Other'],
  materialTypes: [
    'Class Notes',
    'Important Questions',
    'Previous Question Papers',
    'Assignments',
    'Laboratory Materials',
    'PPT Presentations',
    'Reference Books (authorised)',
    'Study Guides',
    'Other',
  ],
};
