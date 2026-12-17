import { Family, FamilyMember, Recipe, RecipeCategory, User } from '@/types';

/**
 * Local UI mock dataset for Phase 2 development.
 * Explicitly non-persistent placeholder data prior to backend API integration in Phase 4.
 */

export const MOCK_CURRENT_USER: User = {
  id: 'user-ananya-04',
  name: 'Ananya Mehta',
  email: 'ananya.mehta@example.com',
  preferredLanguage: 'Hinglish',
};

export const MOCK_FAMILY: Family = {
  id: 'fam-mehta-01',
  name: 'Mehta Parivaar Kitchen',
  ownerId: 'user-kamla-01',
  createdAt: '2026-10-12T09:30:00Z',
};

export const MOCK_FAMILY_MEMBERS: FamilyMember[] = [
  {
    id: 'mem-01',
    familyId: MOCK_FAMILY.id,
    userId: 'user-kamla-01',
    name: 'Kamla Mehta (Dadi)',
    email: 'kamla.mehta@example.com',
    role: 'OWNER',
    relation: 'Grandmother',
    joinedAt: '2026-10-12T09:30:00Z',
  },
  {
    id: 'mem-02',
    familyId: MOCK_FAMILY.id,
    userId: 'user-rajesh-02',
    name: 'Rajesh Mehta',
    email: 'rajesh.mehta@example.com',
    role: 'MEMBER',
    relation: 'Father',
    joinedAt: '2026-10-14T14:15:00Z',
  },
  {
    id: 'mem-03',
    familyId: MOCK_FAMILY.id,
    userId: 'user-priya-03',
    name: 'Priya Mehta',
    email: 'priya.mehta@example.com',
    role: 'MEMBER',
    relation: 'Mother',
    joinedAt: '2026-10-14T16:40:00Z',
  },
  {
    id: 'mem-04',
    familyId: MOCK_FAMILY.id,
    userId: 'user-ananya-04',
    name: 'Ananya Mehta',
    email: 'ananya.mehta@example.com',
    role: 'MEMBER',
    relation: 'Granddaughter',
    joinedAt: '2026-10-15T11:05:00Z',
  },
  {
    id: 'mem-05',
    familyId: MOCK_FAMILY.id,
    userId: 'user-kabir-05',
    name: 'Kabir Mehta',
    email: 'kabir.mehta@example.com',
    role: 'MEMBER',
    relation: 'Grandson',
    joinedAt: '2026-10-18T19:20:00Z',
  },
];

export const RECIPE_CATEGORIES: RecipeCategory[] = [
  'Curries & Dal',
  'Breads & Rice',
  'Snacks & Chaat',
  'Sweets & Desserts',
  'Chutneys & Pickles',
  'Beverages',
];

export const MOCK_RECIPES: Recipe[] = [
  {
    id: 'rec-kali-dal',
    title: "Dadi's Slow-Simmered Kali Dal",
    description:
      'Velvety whole black urad dal simmered gently with ginger, heirloom tomatoes, and hand-churned white butter.',
    familyId: MOCK_FAMILY.id,
    contributorId: 'user-kamla-01',
    contributorName: 'Kamla Mehta (Dadi)',
    category: 'Curries & Dal',
    preparationTime: '1 hr 15 mins',
    servings: 6,
    originalLanguage: 'Hindi',
    originalTranscript:
      'Raat bhar ek katori kaali urad dal bhigo do. Subah thoda sa namak aur adrak daal ke dheemi aanch par pakao. Tadke ke liye andaaz se makkhan aur do tamatar pees ke daalna.',
    familyStory:
      'Every winter Sunday in Jaipur, Dadi started this pot early in the morning so the whole courtyard smelled of roasted cumin and makkhan by lunchtime.',
    status: 'PUBLISHED',
    createdAt: '2026-11-02T08:45:00Z',
    ingredients: [
      {
        name: 'Whole Black Urad Dal',
        quantity: '1 katori (approx. 1 cup)',
        originalPhrase: 'ek katori kaali urad dal',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Salt',
        quantity: 'thoda sa',
        originalPhrase: 'thoda sa namak',
        certainty: 'EXPLICIT',
      },
      {
        name: 'White Butter (Makkhan)',
        quantity: 'andaaz se',
        originalPhrase: 'andaaz se makkhan',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Tomatoes',
        quantity: '2 medium',
        originalPhrase: 'do tamatar pees ke',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Fresh Ginger',
        quantity: 'as needed',
        originalPhrase: 'adrak daal ke',
        certainty: 'INFERRED',
      },
    ],
    instructions: [
      {
        stepNumber: 1,
        instruction:
          'Wash and soak the whole black urad dal overnight in plenty of water.',
      },
      {
        stepNumber: 2,
        instruction:
          'Simmer slowly on low heat with thoda sa namak and julienned ginger until creamy.',
      },
      {
        stepNumber: 3,
        instruction:
          'Prepare a tempering with andaaz se makkhan and pureed tomatoes, fold into the dal, and simmer for 15 more minutes.',
      },
    ],
  },
  {
    id: 'rec-masala-chai',
    title: 'Monsoon Masala Chai with Fresh Adrak',
    description:
      'Brisk Assam tea brewed with crushed ginger, green cardamom pods, and whole milk for rainy afternoons.',
    familyId: MOCK_FAMILY.id,
    contributorId: 'user-rajesh-02',
    contributorName: 'Rajesh Mehta',
    category: 'Beverages',
    preparationTime: '12 mins',
    servings: 4,
    originalLanguage: 'Hinglish',
    originalTranscript:
      'Char cup paani aur milk equal rakhna, matlab two cups water first boil karo. Usmein ek inch crushed adrak, two ilaichi, aur do chammach chai patti daalo. Cheeni andaaz se.',
    familyStory:
      'Papa refuses to use pre-ground chai masala—only freshly pounded ginger and cardamom in the brass mortar.',
    status: 'PUBLISHED',
    createdAt: '2026-11-08T16:10:00Z',
    ingredients: [
      {
        name: 'Water',
        quantity: '2 cups',
        originalPhrase: 'two cups water',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Whole Milk',
        quantity: '2 cups',
        originalPhrase: 'char cup paani aur milk equal rakhna',
        certainty: 'INFERRED',
      },
      {
        name: 'Fresh Ginger (Adrak)',
        quantity: '1 inch piece',
        originalPhrase: 'ek inch crushed adrak',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Green Cardamom (Ilaichi)',
        quantity: '2 pods',
        originalPhrase: 'two ilaichi',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Loose Black Tea Leaves',
        quantity: '2 teaspoons',
        originalPhrase: 'do chammach chai patti',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Sugar',
        quantity: 'andaaz se',
        originalPhrase: 'cheeni andaaz se',
        certainty: 'EXPLICIT',
      },
    ],
    instructions: [
      {
        stepNumber: 1,
        instruction:
          'Crush the ginger and cardamom pods together gently in a mortar and pestle.',
      },
      {
        stepNumber: 2,
        instruction:
          'Bring water to a rolling boil with the crushed aromatics, then add tea leaves and simmer for 2 minutes.',
      },
      {
        stepNumber: 3,
        instruction:
          'Pour in the milk and sugar andaaz se, let it rise twice on medium flame, and strain into warm cups.',
      },
    ],
  },
  {
    id: 'rec-aloo-paratha',
    title: "Mummy's Crispy Aloo Paratha",
    description:
      'Golden whole-wheat flatbreads stuffed with spiced mashed potatoes, green chillies, and fresh coriander.',
    familyId: MOCK_FAMILY.id,
    contributorId: 'user-priya-03',
    contributorName: 'Priya Mehta',
    category: 'Breads & Rice',
    preparationTime: '40 mins',
    servings: 4,
    originalLanguage: 'Hinglish',
    originalTranscript:
      'Boiled aloo four le lo aur acche se mash karo taaki lumps na rahen. Usmein ek mutthi kati hui dhaniya, thoda sa ajwain, jeera powder, aur namak swaad anusaar daalo. Ghee se tawa par sekna.',
    familyStory:
      'Packed in foil for every train journey and road trip—always served alongside cold dahi and mango pickle.',
    status: 'PUBLISHED',
    createdAt: '2026-11-14T10:25:00Z',
    ingredients: [
      {
        name: 'Boiled Potatoes',
        quantity: '4 medium',
        originalPhrase: 'boiled aloo four le lo',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Fresh Coriander Leaves',
        quantity: 'ek mutthi (a handful)',
        originalPhrase: 'ek mutthi kati hui dhaniya',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Carom Seeds (Ajwain)',
        quantity: 'thoda sa',
        originalPhrase: 'thoda sa ajwain',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Salt',
        quantity: 'swaad anusaar (to taste)',
        originalPhrase: 'namak swaad anusaar',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Whole Wheat Flour (Atta)',
        quantity: 'as needed for soft dough',
        originalPhrase: 'tawa par sekna (dough implied)',
        certainty: 'UNKNOWN',
      },
    ],
    instructions: [
      {
        stepNumber: 1,
        instruction:
          'Knead whole wheat flour with water into a soft, pliable dough and rest for 15 minutes.',
      },
      {
        stepNumber: 2,
        instruction:
          'Mash boiled potatoes smoothly and fold in ek mutthi chopped coriander, thoda sa ajwain, roasted cumin powder, and salt swaad anusaar.',
      },
      {
        stepNumber: 3,
        instruction:
          'Stuff dough balls evenly, roll gently without tearing, and griddle-roast with ghee until crisp and golden.',
      },
    ],
  },
  {
    id: 'rec-aam-achaar',
    title: "Nani's Raw Mango Hing Achaar",
    description:
      'Sun-cured tart green mango pickle infused with roasted mustard, fenugreek, and fragrant asafoetida.',
    familyId: MOCK_FAMILY.id,
    contributorId: 'user-kamla-01',
    contributorName: 'Kamla Mehta (Dadi)',
    category: 'Chutneys & Pickles',
    preparationTime: '45 mins + sun curing',
    servings: 20,
    originalLanguage: 'Hindi',
    originalTranscript:
      'Kacchi kairi ek kilo kaat ke dhoop mein sukhana. Rai aur methi dana halka bhoon ke pees lo. Sarson ka tel garam karke thanda karo, phir chutki bhar hing aur haldi mila ke martaban mein bhar do.',
    familyStory:
      'Glass martabans lined the terrace parapet every May; no one was allowed to touch the pickle with a wet spoon.',
    status: 'APPROVED',
    createdAt: '2026-11-19T12:00:00Z',
    ingredients: [
      {
        name: 'Raw Green Mangoes (Kairi)',
        quantity: '1 kg',
        originalPhrase: 'kacchi kairi ek kilo',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Mustard Oil',
        quantity: 'as needed to submerge',
        originalPhrase: 'sarson ka tel garam karke',
        certainty: 'INFERRED',
      },
      {
        name: 'Asafoetida (Hing)',
        quantity: 'chutki bhar (a pinch)',
        originalPhrase: 'chutki bhar hing',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Mustard & Fenugreek Seeds',
        quantity: 'andaaz se',
        originalPhrase: 'rai aur methi dana halka bhoon ke',
        certainty: 'UNKNOWN',
      },
    ],
    instructions: [
      {
        stepNumber: 1,
        instruction:
          'Cut raw mangoes into even cubes and dry them in bright afternoon sun for 4–5 hours.',
      },
      {
        stepNumber: 2,
        instruction:
          'Lightly toast mustard and fenugreek seeds and coarsely grind them.',
      },
      {
        stepNumber: 3,
        instruction:
          'Heat mustard oil until smoking, cool completely, mix in chutki bhar hing, turmeric, and mango pieces, then store in a dry glass jar.',
      },
    ],
  },
  {
    id: 'rec-kanda-poha',
    title: 'Sunday Morning Kanda Poha',
    description:
      'Light flattened rice tempered with mustard seeds, sweet onions, curry leaves, roasted peanuts, and lemon.',
    familyId: MOCK_FAMILY.id,
    contributorId: 'user-ananya-04',
    contributorName: 'Ananya Mehta',
    category: 'Snacks & Chaat',
    preparationTime: '20 mins',
    servings: 3,
    originalLanguage: 'English',
    originalTranscript:
      'Rinse 2 cups thick poha briefly and drain so it stays fluffy. Saute mustard seeds, curry leaves, a handful of peanuts, and 1 sliced onion with a pinch of turmeric. Toss gently and finish with lemon juice.',
    familyStory:
      'My go-to breakfast whenever cousins stay over—quick, bright, and topped with crisp sev.',
    status: 'PUBLISHED',
    createdAt: '2026-11-24T09:15:00Z',
    ingredients: [
      {
        name: 'Thick Flattened Rice (Poha)',
        quantity: '2 cups',
        originalPhrase: '2 cups thick poha',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Onion',
        quantity: '1 medium, sliced',
        originalPhrase: '1 sliced onion',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Raw Peanuts',
        quantity: 'a handful',
        originalPhrase: 'a handful of peanuts',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Turmeric Powder',
        quantity: 'a pinch',
        originalPhrase: 'a pinch of turmeric',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Fresh Lemon Juice',
        quantity: 'as needed',
        originalPhrase: 'finish with lemon juice',
        certainty: 'INFERRED',
      },
    ],
    instructions: [
      {
        stepNumber: 1,
        instruction:
          'Rinse thick poha in a colander for 10 seconds and let it drain and soften while preparing the tempering.',
      },
      {
        stepNumber: 2,
        instruction:
          'Pop mustard seeds in warm oil, crisp the peanuts and curry leaves, then soften the sliced onion with a pinch of turmeric.',
      },
      {
        stepNumber: 3,
        instruction:
          'Fold in the drained poha gently, steam covered for 2 minutes on low heat, and squeeze fresh lemon juice before serving.',
      },
    ],
  },
  {
    id: 'rec-besan-ladoo',
    title: 'Festive Besan Ladoo',
    description:
      'Slow-roasted chickpea flour sweets scented with cardamom and rolled with crunchy crushed almonds.',
    familyId: MOCK_FAMILY.id,
    contributorId: 'user-kabir-05',
    contributorName: 'Kabir Mehta',
    category: 'Sweets & Desserts',
    preparationTime: '50 mins',
    servings: 14,
    originalLanguage: 'Hinglish',
    originalTranscript:
      'Mota besan do cup lo aur dheemi aanch par ghee ke saath bhoono jab tak nutty khushboo na aaye. Thanda hone par bura cheeni andaaz se aur thoda sa ilaichi powder daal ke ladoo baandho.',
    familyStory:
      'Recorded during Diwali prep—Kabir still asks Dadi to test the roast color before turning off the stove.',
    status: 'DRAFT',
    createdAt: '2026-12-01T18:05:00Z',
    ingredients: [
      {
        name: 'Coarse Chickpea Flour (Mota Besan)',
        quantity: '2 cups',
        originalPhrase: 'mota besan do cup',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Pure Ghee',
        quantity: 'as needed for roasting',
        originalPhrase: 'ghee ke saath bhoono',
        certainty: 'UNKNOWN',
      },
      {
        name: 'Bura Sugar',
        quantity: 'andaaz se',
        originalPhrase: 'bura cheeni andaaz se',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Cardamom Powder',
        quantity: 'thoda sa',
        originalPhrase: 'thoda sa ilaichi powder',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Roasted Almonds',
        quantity: 'optional garnish',
        originalPhrase: 'implied festive garnish',
        certainty: 'INFERRED',
      },
    ],
    instructions: [
      {
        stepNumber: 1,
        instruction:
          'Roast coarse besan in melted ghee on the lowest flame, stirring continuously until golden and fragrant.',
      },
      {
        stepNumber: 2,
        instruction:
          'Cool the mixture until warm to the touch—never add sugar while piping hot.',
      },
      {
        stepNumber: 3,
        instruction:
          'Mix in bura sugar andaaz se and thoda sa cardamom powder, then roll into smooth round ladoos.',
      },
    ],
  },
];
