export const museums = [
  {
    name: "Louvre Museum", city: "Paris", country: "France", lon: 2.3376, lat: 48.8606,
    works: [
      ["Mona Lisa", "Leonardo da Vinci", "c. 1503–1519", "Mona Lisa"],
      ["Liberty Leading the People", "Eugène Delacroix", "1830", "Liberty Leading the People"],
      ["The Raft of the Medusa", "Théodore Géricault", "1818–1819", "The Raft of the Medusa"],
    ],
  },
  {
    name: "The National Gallery", city: "London", country: "United Kingdom", lon: -0.1283, lat: 51.5089,
    works: [
      ["The Arnolfini Portrait", "Jan van Eyck", "1434", "Arnolfini Portrait"],
      ["The Fighting Temeraire", "J. M. W. Turner", "1839", "The Fighting Temeraire"],
      ["The Ambassadors", "Hans Holbein the Younger", "1533", "The Ambassadors (Holbein)"],
    ],
  },
  {
    name: "Rijksmuseum", city: "Amsterdam", country: "Netherlands", lon: 4.8852, lat: 52.3600,
    works: [
      ["The Night Watch", "Rembrandt van Rijn", "1642", "The Night Watch"],
      ["The Milkmaid", "Johannes Vermeer", "c. 1658–1660", "The Milkmaid (Vermeer)"],
      ["Woman Reading a Letter", "Johannes Vermeer", "c. 1663", "Woman Reading a Letter (Vermeer)"],
    ],
  },
  {
    name: "Museo del Prado", city: "Madrid", country: "Spain", lon: -3.6921, lat: 40.4138,
    works: [
      ["Las Meninas", "Diego Velázquez", "1656", "Las Meninas"],
      ["The Garden of Earthly Delights", "Hieronymus Bosch", "c. 1490–1510", "The Garden of Earthly Delights"],
      ["The Third of May 1808", "Francisco Goya", "1814", "The Third of May 1808"],
    ],
  },
  {
    name: "Uffizi Gallery", city: "Florence", country: "Italy", lon: 11.2559, lat: 43.7687,
    works: [
      ["The Birth of Venus", "Sandro Botticelli", "c. 1484–1486", "The Birth of Venus (Botticelli)"],
      ["Primavera", "Sandro Botticelli", "c. 1482", "Primavera (Botticelli)"],
      ["Annunciation", "Leonardo da Vinci", "c. 1472–1475", "Annunciation (Leonardo)"],
    ],
  },
  {
    name: "Kunsthistorisches Museum", city: "Vienna", country: "Austria", lon: 16.3614, lat: 48.2038,
    works: [
      ["Hunters in the Snow", "Pieter Bruegel the Elder", "1565", "Hunters in the Snow"],
      ["The Peasant Wedding", "Pieter Bruegel the Elder", "c. 1567", "The Peasant Wedding"],
      ["The Art of Painting", "Johannes Vermeer", "c. 1666–1668", "The Art of Painting"],
    ],
  },
  {
    name: "The Metropolitan Museum of Art", city: "New York", country: "United States", lon: -73.9632, lat: 40.7794,
    works: [
      ["The Death of Socrates", "Jacques-Louis David", "1787", "The Death of Socrates"],
      ["The Harvesters", "Pieter Bruegel the Elder", "1565", "The Harvesters (painting)"],
      ["The Horse Fair", "Rosa Bonheur", "1852–1855", "The Horse Fair"],
    ],
  },
  {
    name: "Gemäldegalerie", city: "Berlin", country: "Germany", lon: 13.3651, lat: 52.5086,
    works: [
      ["The Glass of Wine", "Johannes Vermeer", "c. 1659–1661", "The Glass of Wine"],
      ["Woman with a Pearl Necklace", "Johannes Vermeer", "c. 1662–1665", "Woman with a Pearl Necklace"],
      ["Netherlandish Proverbs", "Pieter Bruegel the Elder", "1559", "Netherlandish Proverbs"],
    ],
  },
  {
    name: "Royal Museums of Fine Arts of Belgium", city: "Brussels", country: "Belgium", lon: 4.3587, lat: 50.8419,
    works: [
      ["The Death of Marat", "Jacques-Louis David", "1793", "The Death of Marat"],
      ["The Census at Bethlehem", "Pieter Bruegel the Elder", "1566", "The Census at Bethlehem"],
      ["The Fall of the Rebel Angels", "Pieter Bruegel the Elder", "1562", "The Fall of the Rebel Angels (Bruegel)"],
    ],
  },
  {
    name: "State Hermitage Museum", city: "Saint Petersburg", country: "Russia", lon: 30.3138, lat: 59.9405,
    works: [
      ["The Return of the Prodigal Son", "Rembrandt van Rijn", "c. 1668", "The Return of the Prodigal Son (Rembrandt)"],
      ["Madonna Litta", "Leonardo da Vinci (attributed)", "c. 1490", "Madonna Litta"],
      ["Benois Madonna", "Leonardo da Vinci", "c. 1478–1480", "Benois Madonna"],
    ],
  },
  {
    name: "National Gallery of Victoria", city: "Melbourne", country: "Australia", lon: 144.9694, lat: -37.8226,
    works: [
      ["Shearing the Rams", "Tom Roberts", "1890", "Shearing the Rams"],
      ["The Purple Noon's Transparent Might", "Arthur Streeton", "1896", "The purple noon's transparent might"],
      ["The Banquet of Cleopatra", "Giovanni Battista Tiepolo", "1744", "The Banquet of Cleopatra (Tiepolo)"],
    ],
  },
].map(museum => ({
  ...museum,
  works: museum.works.map(([title, artist, year, article]) => ({ title, artist, year, article })),
}));
