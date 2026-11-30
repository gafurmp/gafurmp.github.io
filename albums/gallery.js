const outdoorsPhotoFiles = [
  "83DD0CD3-1C9E-4D7F-A677-6CF30118F14B.JPG",
  "IMG_4798.jpg",
  "IMG_5008.jpg",
  "IMG_5117.jpg",
  "IMG_5285.jpg",
  "IMG_5509.jpg",
  "IMG_5520.jpg",
  "IMG_5844.jpg",
  "IMG_5851.jpg",
  "IMG_5886.jpg",
  "IMG_5893.jpg",
  "IMG_5894.jpg",
  "IMG_5895.jpg",
  "IMG_5898.jpg",
  "IMG_5961.jpg",
  "IMG_6023.jpg",
  "IMG_6051.jpg",
  "IMG_6056.jpg",
  "IMG_6160.jpg",
  "IMG_6175.jpg",
  "IMG_6181.jpg",
  "IMG_6262.jpg",
  "IMG_6379.jpg",
  "IMG_6549.jpg",
  "IMG_6784.jpg",
  "IMG_6799.jpg",
  "IMG_6918.jpg",
  "IMG_6938.jpg",
  "IMG_7046.jpg",
  "IMG_7080.jpg",
  "IMG_7103.jpg",
  "IMG_7105.jpg",
  "IMG_7110.jpg",
  "IMG_7167.jpg",
  "IMG_7170.jpg",
  "IMG_7395.jpg",
  "IMG_7396.jpg",
  "IMG_7426.jpg",
  "IMG_7458.jpg",
  "IMG_7471.jpg",
  "IMG_7518.jpg",
  "IMG_7553.jpg",
  "IMG_7563.jpg",
  "IMG_7568.jpg",
  "IMG_7668.jpg",
];

const outdoorsPhotos = outdoorsPhotoFiles.map((filename, index) => {
  const photoNumber = String(index + 1).padStart(2, "0");
  return {
    src: `albums/outdoors/${filename}`,
    alt: `Outdoor photo ${photoNumber}`,
  };
});

const runningPhotoFiles = [
  "2DCF28B1-6B35-4215-9E56-68C8550B27B5.JPG",
  "332da0b2-998b-482e-8038-0609b681a72c.JPG",
  "IMG_4731.JPG",
  "IMG_5629.jpg",
  "IMG_6480.JPG",
];

const runningPhotos = runningPhotoFiles.map((filename, index) => {
  const photoNumber = String(index + 1).padStart(2, "0");
  return {
    src: `albums/running/${filename}`,
    alt: `Running photo ${photoNumber}`,
  };
});

const galleryAlbums = [
  {
    title: "Running",
    photos: [
      {
        src: "assets/abdul-running.jpg",
        alt: "Abdul running on a country road",
      },
      ...runningPhotos,
    ],
  },
  { title: "Hiking", photos: [] },
  { title: "Outdoors", photos: outdoorsPhotos },
];
