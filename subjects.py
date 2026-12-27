"""
What a clip must show for each topic, by topic index.
"snow leopard | irbis" means (snow AND leopard) OR irbis. Singular words.
Every topic needs an entry; tests fail if one is missing.
"""
MUST = {
    0: 'fireplace | fire log | fire wood | fire hearth',  # Cozy Fireplace
    1: 'rainforest | rain forest | jungle rain | tropical forest',  # Rain Forest
    2: 'ocean wave | sea wave | beach wave | surf wave | shore wave',  # Ocean Waves
    3: 'waterfall | cascade',  # Waterfall
    4: 'lightning | thunderstorm | thunder | storm cloud | storm rain',  # Thunderstorm
    5: 'snow forest | snow tree | winter forest | snowfall | snow pine',  # Snowy Forest
    6: 'stream | creek | brook | mountain river',  # Mountain Stream
    7: 'night forest | night tree | dark forest | moon forest | star tree | star forest',  # Night Forest
    8: 'tropical beach | palm beach | palm sea | tropical sea | tropical island | palm ocean',  # Tropical Beach
    9: 'bamboo',  # Bamboo Forest
    10: 'desert | dune',  # Desert Wind
    11: 'lake sunrise | lake morning | lake dawn | lake sun | lake mist | lake fog',  # Lakeside Sunrise
    12: 'snowstorm | blizzard | snow storm | snow wind | heavy snow | arctic snow',  # Arctic Snowstorm
    13: 'rapid | whitewater | wild river | river rock | river flow | torrent | river stream',  # River Rapids
    14: 'autumn leaf | fall leaf | autumn tree | autumn forest | fall foliage | maple leaf',  # Autumn Leaves
    15: 'jungle rain | tropical rain | rainforest | rain leaf | jungle | rain palm',  # Jungle Rain
    16: 'meadow | spring flower | wildflower | spring field',  # Spring Meadow
    17: 'cave waterfall | cave water | waterfall rock | grotto | cave',  # Cave Waterfall
    18: 'cherry blossom | sakura | cherry tree | cherry flower',  # Cherry Blossom
    19: 'heavy rain | monsoon | rain tropical | downpour | rain drop | rainfall | rainy',  # Monsoon Rain
    20: 'mountain lake | alpine lake | lake alp | lake mountain',  # Mountain Lake
    21: 'redwood | sequoia | giant tree | tall tree forest | forest california',  # Redwood Forest
    22: 'highland | moor | moorland | scotland | heather',  # Highland Moor
    23: 'mountain fog | mountain mist | mountain cloud | foggy mountain | misty mountain',  # Misty Mountains
    24: 'cliff sea | cliff ocean | cliff coast | cliff wave | cliff beach',  # Coastal Cliffs
    25: 'pine forest | pine tree | conifer | spruce forest | fir forest',  # Pine Forest Morning
    26: 'oasis | desert palm | desert water',  # Desert Oasis
    27: 'bird forest | bird tree | bird branch | songbird | bird morning | bird singing | robin bird',  # Birdsong Dawn
    28: 'campfire | bonfire | camp fire | fire night',  # Evening Campfire
    29: 'fog forest | fog morning | mist forest | foggy | misty forest | morning mist | fog tree',  # Foggy Morning
    30: 'wave rock | wave shore | ocean wave | sea wave | tide | wave beach | wave coast',  # Tidal Waves
    31: 'glacier | glacial',  # Glacier Stream
    32: 'storm palm | tropical storm | hurricane | palm wind | rain palm | tropical rain | storm sea | storm beach',  # Tropical Storm
    33: 'moss | mossy',  # Mossy Glen
    34: 'prairie | grassland sunset | field sunset | grass sunset | steppe',  # Prairie Sunset
    35: 'hot spring | geothermal | geyser | thermal spring',  # Hot Spring
    36: 'cave | cavern | stalactite',  # Deep Cave
    37: 'creek | clear stream | stream stone | stream rock | brook | clear river',  # Crystal Creek
    38: 'cabin snow | cabin winter | hut snow | house snow | cottage snow | lodge snow',  # Snowy Cabin
    39: 'mesa | desert rock | canyon desert | monument valley | desert landscape | butte',  # Windy Mesa
    40: 'night forest | night jungle | dark forest | jungle night | dark jungle | rainforest',  # Rainforest Night
    41: 'island beach | island sea | tropical shore | island shore | tropical beach | island coast | island ocean',  # Island Shore
    42: 'autumn rain | autumn storm | autumn wind | fall rain | rain leaf | storm tree | wind tree',  # Autumn Storm
    43: 'forest path | forest trail | wood path | forest road | path tree',  # Forest Path
    44: 'rocky beach | rock wave | stone beach | rocky shore | pebble beach | rocky coast | rock sea | rock beach',  # Rocky Beach
    45: 'alpine meadow | mountain meadow | mountain flower | alp meadow | alpine flower | mountain grass | mountain pasture',  # Alpine Meadow
    46: 'river sea | river mouth | estuary | delta | river ocean | river aerial',  # River Mouth
    47: 'night grass | cricket | night field | dusk field | evening field | night meadow | dusk meadow | evening meadow | night summer',  # Evening Crickets
    48: 'storm sea | storm ocean | rough sea | stormy sea | storm wave | stormy ocean | rough wave | big wave',  # Storm at Sea
    49: 'desert night | desert star | night dune | star desert | milky way desert | milky way',  # Desert Night
    50: 'mangrove',  # Mangrove Coast
    51: 'sunbeam forest | sunlight forest | sun forest | sun tree | ray forest | sunlight tree | light forest',  # Sunlit Forest
    52: 'tundra | arctic | frozen landscape | snow landscape | snow plain | frozen snow',  # Frozen Tundra
    53: 'fog sea | fog coast | fog beach | mist sea | foggy beach | foggy sea | fog ocean | mist coast | mist beach',  # Coastal Fog
    54: 'old tree | ancient tree | ancient forest | old forest | big tree | oak forest | mossy forest | moss tree',  # Sacred Grove
    55: 'mountain pass | mountain road | mountain cloud | mountain peak | mountain summit',  # Mountain Pass
    56: 'heather | moorland | moor | lavender field | purple flower field',  # Heather Moor
    57: 'jungle waterfall | tropical waterfall | rainforest waterfall | waterfall forest',  # Jungle Waterfall
    58: 'lake mist | lake dawn | lake sunrise | lake morning | lake fog | lake reflection',  # Lake at Dawn
    59: 'cabin snow | cabin winter | hut snow | house snow | cottage snow | winter fireplace | lodge snow',  # Winter Cabin
    60: 'lagoon | turquoise water | turquoise sea | tropical sea | clear sea',  # Tropical Lagoon
    61: 'canyon | gorge',  # Canyon Echo
    62: 'pebble | stone stream | stone river | rock stream | stone water | rock river',  # Pebble Stream
    63: 'meadow sunset | field sunset | grass sunset | meadow evening | meadow dusk | grass evening | field dusk',  # Meadow at Dusk
    64: 'ice cave | glacier cave | glacier | ice cavern',  # Ice Cave
    65: 'bamboo',  # Bamboo Wind
    66: 'cliff sea | cliff ocean | cliff wave | cliff coast | cliff beach',  # Sea Cliffs
    67: 'forest rain | rain tree | rain leaf | rain wood | rain nature | wet forest',  # Forest Rain
    68: 'mountain wind | mountain peak | mountain summit | mountain cloud | mountain snow wind',  # Mountain Wind
    69: 'wetland | marsh | swamp | reed',  # Wetland Dawn
    70: 'cove | bay beach | bay sea | sea rock | hidden beach',  # Ocean Cove
    71: 'autumn rain | autumn forest | wet leaf | fall rain | rain leaf',  # Autumn Forest Rain
    72: 'highland lake | scotland lake | loch | mountain lake | lake hill',  # Highland Lake
    73: 'palm',  # Palm Grove
    74: 'aurora | northern light | polar light',  # Northern Lights Night
    75: 'valley fog | valley mist | valley cloud | foggy valley | misty valley | valley morning',  # Valley Mist
    76: 'garden flower | summer garden | garden | flower bee | flower summer',  # Summer Garden
    77: 'sea cave | ocean cave | cave sea | cave ocean | grotto | sea arch | cave wave',  # Sea Cave
    78: 'desert sunrise | desert sunset | desert morning | desert sun | dune sunrise | dune sun | desert dawn',  # Desert Dawn
    79: 'pine | conifer | spruce | fir forest',  # Pine Ridge
    80: 'delta | estuary | river aerial | wetland | river bird',  # River Delta
    81: 'tropical sunrise | island sunrise | palm sunrise | beach sunrise | sea sunrise | ocean sunrise | tropical sunset',  # Tropical Sunrise
    82: 'snow mountain | snowy mountain | snow peak | snow alp | mountain winter',  # Snowy Mountain
    83: 'garden',  # Secret Garden
    84: 'old tree | ancient tree | ancient forest | old forest | big tree | moss forest | mossy forest | moss tree',  # Ancient Forest
    85: 'coral | reef | tropical fish | underwater fish',  # Reef Sounds
    86: 'waterfall | cascade',  # Cascading Waters
    87: 'lightning | canyon | thunder | storm mountain',  # Thunder Canyon
    88: 'dew | grass drop | water drop grass | drop leaf | wet grass',  # Morning Dew Meadow
    89: 'fern',  # Fern Valley
    90: 'driftwood | beach wood | beach log',  # Driftwood Beach
    91: 'night forest | moon forest | moonlight | moon tree | night tree | full moon',  # Moonlit Forest
    92: 'reed | cattail | pampas grass | tall grass wind',  # Wind Through Reeds
    93: 'waterfall',  # Hidden Waterfall
    94: 'cliff sea | cliff ocean | cliff coast | cliff wind | coast wind | sea cliff',  # Clifftop Wind
    95: 'jungle | rainforest | tropical forest',  # Jungle Morning
    96: 'frozen waterfall | ice waterfall | icicle | waterfall winter | waterfall snow',  # Frozen Waterfall
    97: 'brook | meadow stream | creek | small stream | stream grass',  # Meadow Brook
    98: 'volcanic beach | black sand | black beach | lava beach | iceland beach | lava sea | volcanic island',  # Volcanic Beach
    99: 'lake sunset | lake evening | lake dusk | sunset water reflection',  # Evening Lakeside
}
