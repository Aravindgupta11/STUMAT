-- Seed initial catalog data for Supabase

insert into public.departments (name, code, description) values
  ('CSE', 'CSE', 'Computer Science and Engineering'),
  ('ECE', 'ECE', 'Electronics and Communication Engineering'),
  ('EEE', 'EEE', 'Electrical and Electronics Engineering'),
  ('Mechanical Engineering', 'ME', 'Mechanical Engineering'),
  ('Civil Engineering', 'CE', 'Civil Engineering'),
  ('Information Technology', 'IT', 'Information Technology'),
  ('AI & ML', 'AIML', 'Artificial Intelligence and Machine Learning'),
  ('Data Science', 'DS', 'Data Science and Analytics'),
  ('Other', 'OTH', 'Other disciplines and interdisciplinary courses')
on conflict (name) do nothing;

insert into public.colleges (name, code, city, state) values
  ('Aditya Engineering College', 'AEC', 'Surampalem', 'Andhra Pradesh'),
  ('NIT Trichy', 'NITT', 'Tiruchirappalli', 'Tamil Nadu'),
  ('JNTU Hyderabad', 'JNTUH', 'Hyderabad', 'Telangana'),
  ('VIT Vellore', 'VIT', 'Vellore', 'Tamil Nadu'),
  ('IIIT Hyderabad', 'IIITH', 'Hyderabad', 'Telangana'),
  ('PSG College of Technology', 'PSG', 'Coimbatore', 'Tamil Nadu'),
  ('RV College of Engineering', 'RVCE', 'Bengaluru', 'Karnataka'),
  ('SRM Institute of Science and Technology', 'SRM', 'Chennai', 'Tamil Nadu')
on conflict (name) do nothing;

insert into public.subjects (name, code, department_name, semester) values
  ('Data Structures & Algorithms', 'CS201', 'CSE', 'Semester 3'),
  ('Operating Systems', 'CS301', 'CSE', 'Semester 5'),
  ('Database Management Systems', 'CS302', 'CSE', 'Semester 5'),
  ('Computer Networks', 'CS304', 'CSE', 'Semester 6'),
  ('Digital Electronics', 'EC202', 'ECE', 'Semester 3'),
  ('Signals and Systems', 'EC204', 'ECE', 'Semester 4'),
  ('VLSI Design', 'EC401', 'ECE', 'Semester 7'),
  ('Power Systems', 'EE301', 'EEE', 'Semester 5'),
  ('Control Systems', 'EE204', 'EEE', 'Semester 4'),
  ('Thermodynamics', 'ME201', 'Mechanical Engineering', 'Semester 3'),
  ('Fluid Mechanics', 'ME204', 'Mechanical Engineering', 'Semester 4'),
  ('Structural Analysis', 'CE301', 'Civil Engineering', 'Semester 5'),
  ('Web Technologies', 'IT302', 'Information Technology', 'Semester 5'),
  ('Machine Learning', 'AI301', 'AI & ML', 'Semester 5'),
  ('Deep Learning', 'AI402', 'AI & ML', 'Semester 7'),
  ('Statistical Foundations for Data Science', 'DS201', 'Data Science', 'Semester 3')
on conflict (name, department_name) do nothing;
