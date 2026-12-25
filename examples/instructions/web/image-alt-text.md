---
description: Give every image alt text
paths:
  - '**/*.{html,jsx,tsx,vue}'
added:
  - '<img\s(?!.*\salt=).*>'
match:
  - 'index.html: <img src="dog.jpg">'
  - 'src/Avatar.tsx:   <img src={user.photo} className="avatar" />'
skip:
  - 'index.html: <img src="dog.jpg" alt="A dog asleep on a sofa">'
  - 'index.html: <img src="divider.png" alt="">'
---
Describe what the image shows in `alt`, so people using a screen reader get the same information. If it is only decoration, write `alt=""`.
